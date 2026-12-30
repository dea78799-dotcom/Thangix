"""Validate and parse verified Thangix package sources and their internal module graph."""

import hashlib
import heapq
from dataclasses import dataclass, fields, is_dataclass
from types import MappingProxyType

from .lexer import Lexer, LexerError
from .package_registry import PackageRegistryError, verify_package_files
from .parser import Function, Import, Let, Located, ModuleImport, ParseError, Parser, Struct


class PackageSourceCompilationError(ValueError):
    """A stable source compilation failure with an optional source location."""

    def __init__(self, message, *, code, path=None, line=None, column=None):
        super().__init__(message)
        self.code = code
        self.path = path
        self.line = line
        self.column = column
        self.hint = "Check package source syntax, internal module paths, and manifest exports."


@dataclass(frozen=True)
class PackageSourceCompilation:
    """Parsed source files, module graph, and validated package exports."""

    name: str
    version: str
    entry_path: str
    sources: object
    exports: object
    imports: tuple
    file_digests: object
    module_imports: object
    module_declarations: object
    module_order: tuple


def _fail(message, code, *, path=None, line=None, column=None):
    raise PackageSourceCompilationError(
        message, code=code, path=path, line=line, column=column
    )


def _declaration(statement):
    if isinstance(statement, (Function, Struct, Let)):
        return statement.name
    return None


def _walk(node):
    """Yield AST nodes recursively without following runtime objects."""
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif is_dataclass(node):
        yield node
        for field in fields(node):
            yield from _walk(getattr(node, field.name))


def _valid_module_path(path):
    if type(path) is not str or not path.endswith(".thx"):
        return False
    if path.startswith("/") or "\\" in path:
        return False
    parts = path.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _module_order(entry_path, graph):
    reachable = set()
    pending = [entry_path]
    while pending:
        path = pending.pop()
        if path in reachable:
            continue
        reachable.add(path)
        pending.extend(graph[path] - reachable)

    remaining = {path: set(graph[path]) & reachable for path in reachable}
    dependents = {path: set() for path in reachable}
    for path, dependencies in remaining.items():
        for dependency in dependencies:
            dependents[dependency].add(path)

    ready = [path for path, dependencies in remaining.items() if not dependencies]
    heapq.heapify(ready)
    ordered = []
    while ready:
        path = heapq.heappop(ready)
        ordered.append(path)
        for dependent in sorted(dependents[path]):
            remaining[dependent].remove(path)
            if not remaining[dependent]:
                heapq.heappush(ready, dependent)

    if len(ordered) != len(reachable):
        cyclic = sorted(path for path, dependencies in remaining.items() if dependencies)
        _fail(
            "Circular internal module dependency involving '{}'".format(cyclic[0]),
            "E0627",
            path=cyclic[0],
        )
    return tuple(ordered)

def compile_package_sources(manifest, file_contents):
    """Verify package bytes, parse all .thx files, and validate internal imports."""
    try:
        verified = verify_package_files(manifest, file_contents)
    except PackageRegistryError as error:
        code = "E0621" if error.code == "E0553" else "E0620"
        _fail(str(error), code)

    entry_path = manifest.get("entry")
    if type(entry_path) is not str or not entry_path.endswith(".thx"):
        _fail("Package entry must be a Thangix .thx source file", "E0620")

    parsed_sources = {}
    for path in sorted(verified):
        if not path.endswith(".thx"):
            continue
        try:
            source = verified[path].decode("utf-8")
        except UnicodeDecodeError:
            _fail("Thangix source must be valid UTF-8", "E0622", path=path)
        try:
            parsed_sources[path] = Parser(Lexer(source).tokenize()).parse()
        except (LexerError, ParseError) as error:
            _fail(
                str(error), "E0623", path=path,
                line=error.line, column=error.column,
            )
        except RecursionError:
            _fail("Maximum source compilation nesting depth exceeded", "E0623", path=path)

    if entry_path not in parsed_sources:
        _fail("Package entry source is missing from the verified source set", "E0620")

    declarations_by_path = {}
    module_imports = {}
    graph = {}
    standard_imports_by_path = {}

    for path, program in parsed_sources.items():
        declarations = {}
        aliases = set()
        imports = []
        standard_names = {node.name for node in _walk(program) if isinstance(node, Import)}
        standard_imports_by_path[path] = {
            statement.name
            for located in program.statements
            if isinstance(
                statement := located.statement if isinstance(located, Located) else located,
                Import,
            )
        }
        graph[path] = set()

        for located in program.statements:
            statement = located.statement if isinstance(located, Located) else located
            name = _declaration(statement)
            if name is not None:
                if name in declarations:
                    _fail(
                        "Duplicate top-level declaration '{}' in module".format(name),
                        "E0625", path=path,
                        line=located.line if isinstance(located, Located) else None,
                        column=located.column if isinstance(located, Located) else None,
                    )
                declarations[name] = statement

        for node in _walk(program):
            if isinstance(node, ModuleImport):
                target = node.path
                if not _valid_module_path(target) or target not in parsed_sources:
                    _fail(
                        "Internal module '{}' is not present in the verified source set".format(target),
                        "E0626", path=path,
                    )
                if target == path:
                    _fail("A module cannot import itself", "E0627", path=path)
                if node.alias in aliases or node.alias in declarations or node.alias in standard_names:
                    _fail(
                        "Duplicate internal module alias or declaration '{}'".format(node.alias),
                        "E0628", path=path,
                    )
                aliases.add(node.alias)
                imports.append((target, node.alias))
                graph[path].add(target)

        declarations_by_path[path] = tuple(declarations)
        module_imports[path] = tuple(imports)

    order = _module_order(entry_path, graph)
    standard_imports = tuple(sorted({
        name for path in order for name in standard_imports_by_path[path]
    }))
    entry_declarations = {}
    for located in parsed_sources[entry_path].statements:
        statement = located.statement if isinstance(located, Located) else located
        name = _declaration(statement)
        if name is not None:
            entry_declarations[name] = statement

    exports = {}
    for name in manifest["exports"]:
        declaration = entry_declarations.get(name)
        if declaration is None:
            _fail(
                "Manifest export '{}' is not declared at the package entry's top level".format(name),
                "E0624", path=entry_path,
            )
        exports[name] = declaration

    return PackageSourceCompilation(
        name=manifest["name"],
        version=manifest["version"],
        entry_path=entry_path,
        sources=MappingProxyType(dict(parsed_sources)),
        exports=MappingProxyType(exports),
        imports=standard_imports,
        file_digests=MappingProxyType({
            path: "sha256:" + hashlib.sha256(data).hexdigest()
            for path, data in verified.items()
        }),
        module_imports=MappingProxyType(dict(module_imports)),
        module_declarations=MappingProxyType(dict(declarations_by_path)),
        module_order=order,
    )
