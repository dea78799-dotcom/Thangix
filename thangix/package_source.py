"""Validate and parse verified Thangix package source files without executing them."""

import hashlib
from dataclasses import dataclass
from types import MappingProxyType

from .lexer import Lexer, LexerError
from .package_registry import PackageRegistryError, verify_package_files
from .parser import Function, Import, Let, Located, ParseError, Parser, Struct


class PackageSourceCompilationError(ValueError):
    """A stable source compilation failure with an optional source location."""

    def __init__(self, message, *, code, path=None, line=None, column=None):
        super().__init__(message)
        self.code = code
        self.path = path
        self.line = line
        self.column = column
        self.hint = "Check package source syntax and ensure manifest exports name top-level declarations."


@dataclass(frozen=True)
class PackageSourceCompilation:
    """Parsed package source and the entry module's validated public declarations."""

    name: str
    version: str
    entry_path: str
    sources: object
    exports: object
    imports: tuple
    file_digests: object


def _fail(message, code, *, path=None, line=None, column=None):
    raise PackageSourceCompilationError(
        message, code=code, path=path, line=line, column=column
    )


def _declaration(statement):
    if isinstance(statement, (Function, Struct, Let)):
        return statement.name
    return None


def compile_package_sources(manifest, file_contents):
    """Verify package bytes, parse every .thx file, and bind exports to entry declarations.

    The function is a pure in-memory compiler front end. It emits parsed AST
    objects, not executable bytecode, and never evaluates package statements.
    """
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
                str(error),
                "E0623",
                path=path,
                line=error.line,
                column=error.column,
            )
        except RecursionError:
            _fail("Maximum source compilation nesting depth exceeded", "E0623", path=path)

    if entry_path not in parsed_sources:
        _fail("Package entry source is missing from the verified source set", "E0620")

    entry_ast = parsed_sources[entry_path]
    declarations = {}
    imports = []
    for located in entry_ast.statements:
        statement = located.statement if isinstance(located, Located) else located
        name = _declaration(statement)
        if name is not None:
            if name in declarations:
                _fail(
                    f"Duplicate top-level declaration '{name}' in package entry",
                    "E0625",
                    path=entry_path,
                    line=located.line if isinstance(located, Located) else None,
                    column=located.column if isinstance(located, Located) else None,
                )
            declarations[name] = statement
        elif isinstance(statement, Import) and statement.name not in imports:
            imports.append(statement.name)

    exports = {}
    for name in manifest["exports"]:
        declaration = declarations.get(name)
        if declaration is None:
            _fail(
                f"Manifest export '{name}' is not declared at the package entry's top level",
                "E0624",
                path=entry_path,
            )
        exports[name] = declaration

    return PackageSourceCompilation(
        name=manifest["name"],
        version=manifest["version"],
        entry_path=entry_path,
        sources=MappingProxyType(dict(parsed_sources)),
        exports=MappingProxyType(exports),
        imports=tuple(imports),
        file_digests=MappingProxyType({
            path: "sha256:" + hashlib.sha256(data).hexdigest()
            for path, data in verified.items()
        }),
    )
