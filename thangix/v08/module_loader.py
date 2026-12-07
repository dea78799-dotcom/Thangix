"""Local, deterministic module graph loading for Thangix v0.8.

This stage resolves and validates module dependencies. It does not execute modules.
"""
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from . import ast
from .parser import Parser, ParseError
from .lexer import LexerError
from .typechecker import TypeChecker, TypeCheckError


class ModuleLoadError(Exception):
    """Raised when a v0.8 module graph cannot be resolved or validated."""


@dataclass
class ModuleUnit:
    path: Path
    program: ast.Program
    exports: dict = field(default_factory=dict)
    dependencies: list = field(default_factory=list)
    dependency_by_import: dict = field(default_factory=dict)


@dataclass
class ModuleGraph:
    entry: ModuleUnit
    modules: dict
    dependency_order: list

    def check_types(self):
        """Type-check every module, making only direct imports visible."""
        entries = [
            (unit, declaration)
            for unit in self.dependency_order
            for declaration in unit.program.declarations
            if isinstance(declaration, ast.FunctionDecl) and declaration.entry
        ]
        if len(entries) > 1:
            raise ModuleLoadError("A program can declare only one entry function")
        if entries and entries[0][0] is not self.entry:
            raise ModuleLoadError("The entry function must be declared in the entry module")
        for unit in self.dependency_order:
            imported = []
            imported_names = set()
            local_names = {
                declaration.name for declaration in unit.program.declarations
            }
            for import_decl in unit.program.imports:
                dependency = self._dependency_for(unit, import_decl.path)
                for name in import_decl.names:
                    if name in imported_names:
                        raise ModuleLoadError(
                            f"{unit.path}: imported name '{name}' is declared more than once"
                        )
                    imported_names.add(name)
                    if name in local_names:
                        raise ModuleLoadError(
                            f"{unit.path}: imported name '{name}' conflicts with a local declaration"
                        )
                    imported.append(dependency.exports[name])
            try:
                TypeChecker().check(unit.program, imported_declarations=imported)
            except TypeCheckError as exc:
                raise ModuleLoadError(f"{unit.path}: {exc}") from exc
        return self

    @staticmethod
    def _dependency_for(unit, import_path):
        dependency = unit.dependency_by_import.get(import_path)
        if dependency is None:
            raise ModuleLoadError(
                f"{unit.path}: internal error resolving import '{import_path}'"
            )
        return dependency


class ModuleLoader:
    def __init__(self, project_root):
        self.root = Path(project_root).expanduser().resolve()
        if not self.root.is_dir():
            raise ModuleLoadError(f"Project root is not a directory: {self.root}")
        self._modules = {}
        self._module_names = {}
        self._active = []
        self._order = []

    def load(self, entry_file):
        """Load an entry source and all local dependencies into a validated graph."""
        self._modules.clear()
        self._module_names.clear()
        self._active.clear()
        self._order.clear()

        entry_path = Path(entry_file).expanduser()
        if not entry_path.is_absolute():
            entry_path = self.root / entry_path
        entry_path = entry_path.resolve()
        if not self._is_within_root(entry_path):
            raise ModuleLoadError("Entry file must be inside the project root")
        if entry_path.suffix != ".thx":
            raise ModuleLoadError("Thangix source files must use the .thx extension")
        entry = self._load_path(entry_path)
        return ModuleGraph(entry, dict(self._modules), list(self._order))

    def _load_path(self, path):
        path = path.resolve()
        if not self._is_within_root(path):
            raise ModuleLoadError(f"Module path escapes the project root: {path}")
        if path in self._active:
            start = self._active.index(path)
            chain = self._active[start:] + [path]
            rendered = " -> ".join(self._display(item) for item in chain)
            raise ModuleLoadError(f"Circular import detected: {rendered}")
        if path in self._modules:
            return self._modules[path]
        if path.suffix != ".thx":
            raise ModuleLoadError(f"Module path must end in .thx: {self._display(path)}")
        if not path.is_file():
            raise ModuleLoadError(f"Module file not found: {self._display(path)}")

        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise ModuleLoadError(f"Cannot read module {self._display(path)}: {exc}") from exc
        try:
            program = Parser.from_source(source).parse()
        except (ParseError, LexerError, ValueError) as exc:
            raise ModuleLoadError(f"{self._display(path)}: {exc}") from exc

        previous = self._module_names.get(program.module_name)
        if previous is not None and previous != path:
            raise ModuleLoadError(
                f"Duplicate module identity '{program.module_name}' in "
                f"{self._display(previous)} and {self._display(path)}"
            )

        unit = ModuleUnit(path, program)
        self._active.append(path)
        self._module_names[program.module_name] = path
        try:
            unit.exports = self._collect_exports(unit)
            self._validate_declaration_names(unit)
            imported_names = set()
            for import_decl in program.imports:
                for name in import_decl.names:
                    if name in imported_names:
                        raise ModuleLoadError(
                            f"{self._display(path)}: imported name '{name}' is declared more than once"
                        )
                    imported_names.add(name)
                dependency_path = self._resolve_import(path, import_decl.path)
                dependency = self._load_path(dependency_path)
                unit.dependencies.append(dependency)
                unit.dependency_by_import[import_decl.path] = dependency
                for name in import_decl.names:
                    if name not in dependency.exports:
                        raise ModuleLoadError(
                            f"{self._display(path)}: module '{import_decl.path}' "
                            f"does not export '{name}'"
                        )
            self._modules[path] = unit
            self._order.append(unit)
            return unit
        finally:
            self._active.pop()

    def _resolve_import(self, importer, import_path):
        parsed = urlsplit(import_path)
        if parsed.scheme or parsed.netloc or "\\\\" in import_path or import_path.startswith("/"):
            raise ModuleLoadError(
                f"{self._display(importer)}: absolute paths and URL imports are not allowed"
            )
        relative = Path(import_path)
        if relative.is_absolute() or relative.suffix != ".thx":
            raise ModuleLoadError(
                f"{self._display(importer)}: import must be a relative .thx path"
            )
        candidate = (importer.parent / relative).resolve()
        if not self._is_within_root(candidate):
            raise ModuleLoadError(
                f"{self._display(importer)}: import path escapes the project root"
            )
        return candidate

    def _collect_exports(self, unit):
        exports = {}
        for declaration in unit.program.declarations:
            if not declaration.exported:
                continue
            name = declaration.name
            if name in exports:
                raise ModuleLoadError(
                    f"{self._display(unit.path)}: duplicate exported name '{name}'"
                )
            exports[name] = declaration
        return exports

    def _validate_declaration_names(self, unit):
        names = set()
        for declaration in unit.program.declarations:
            if declaration.name in names:
                raise ModuleLoadError(
                    f"{self._display(unit.path)}: duplicate declaration '{declaration.name}'"
                )
            names.add(declaration.name)

    def _is_within_root(self, path):
        try:
            path.relative_to(self.root)
            return True
        except ValueError:
            return False

    def _display(self, path):
        try:
            return str(path.relative_to(self.root))
        except ValueError:
            return str(path)
