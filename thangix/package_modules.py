"""Bind verified package runtime plans to isolated, explicit export namespaces."""

import re
from types import MappingProxyType


_MAX_MODULES = 256
_MAX_EXPORTS = 256
_MAX_DEPENDENCIES = 128
_PACKAGE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}/[a-z0-9][a-z0-9._-]{0,63}$")
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MODULE_KEYS = {"name", "version", "entry", "exports", "dependencies", "files"}


class ModuleBindingError(ValueError):
    """A stable failure while binding package exports into a runtime environment."""

    def __init__(self, message, *, code):
        super().__init__(message)
        self.code = code
        self.hint = "Check the package runtime plan and ensure each namespace matches its manifest exports."


def _fail(message, code):
    raise ModuleBindingError(message, code=code)


class PackageModule:
    """Read-only package namespace exposing only manifest-declared exports."""

    __slots__ = ("_name", "_version", "_exports", "_dependencies")

    def __init__(self, name, version, exports, dependencies):
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_version", version)
        object.__setattr__(self, "_exports", MappingProxyType(dict(exports)))
        object.__setattr__(self, "_dependencies", MappingProxyType(dict(dependencies)))

    def __setattr__(self, name, value):
        raise AttributeError("PackageModule is read-only")

    @property
    def name(self):
        return self._name

    @property
    def version(self):
        return self._version

    @property
    def export_names(self):
        return tuple(self._exports)

    @property
    def exports(self):
        return self._exports

    @property
    def dependencies(self):
        return self._dependencies

    def get(self, name):
        return self._exports[name]

    def __getitem__(self, name):
        return self.get(name)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self._exports[name]
        except KeyError:
            raise AttributeError(f"Package '{self._name}' does not export '{name}'") from None


class ModuleEnvironment:
    """Immutable lookup table for packages in one resolved dependency closure."""

    __slots__ = ("_modules",)

    def __init__(self, modules):
        object.__setattr__(self, "_modules", MappingProxyType(dict(modules)))

    def __setattr__(self, name, value):
        raise AttributeError("ModuleEnvironment is read-only")

    def get(self, package_name):
        return self._modules[package_name]

    def __getitem__(self, package_name):
        return self.get(package_name)

    def names(self):
        return tuple(self._modules)


def _validate_module_record(record):
    if type(record) is not dict or set(record) != _MODULE_KEYS:
        _fail("Runtime plan contains an invalid module record", "E0610")

    name = record["name"]
    version = record["version"]
    entry = record["entry"]
    exports = record["exports"]
    dependencies = record["dependencies"]
    files = record["files"]

    if type(name) is not str or not _PACKAGE_NAME.fullmatch(name):
        _fail("Runtime plan contains an invalid package name", "E0610")
    if type(version) is not str or not version:
        _fail("Runtime plan contains an invalid package version", "E0610")
    if type(entry) is not str or not entry:
        _fail("Runtime plan contains an invalid package entry", "E0610")
    if type(files) is not dict or any(type(path) is not str or type(data) is not bytes for path, data in files.items()):
        _fail("Runtime plan contains invalid package file data", "E0610")

    if type(exports) is not list or len(exports) > _MAX_EXPORTS:
        _fail("Runtime plan contains an invalid export list", "E0610")
    if any(type(item) is not str or not _IDENTIFIER.fullmatch(item) for item in exports):
        _fail("Runtime plan contains an invalid export name", "E0610")
    if len(exports) != len(set(exports)):
        _fail("Runtime plan contains duplicate export names", "E0610")

    if type(dependencies) is not dict or len(dependencies) > _MAX_DEPENDENCIES:
        _fail("Runtime plan contains an invalid dependency map", "E0610")
    for dependency, required_version in dependencies.items():
        if (
            type(dependency) is not str
            or not _PACKAGE_NAME.fullmatch(dependency)
            or type(required_version) is not str
            or not required_version
        ):
            _fail("Runtime plan contains an invalid dependency pin", "E0610")


def bind_package_modules(runtime_plan, module_values):
    """Bind pre-evaluated export values to a verified dependency-first runtime plan.

    This host-side operation does not parse or execute package source. The caller
    must supply values produced by a separately trusted execution stage.
    """
    if (
        type(runtime_plan) is not dict
        or set(runtime_plan) != {"root", "modules"}
        or type(runtime_plan["modules"]) is not list
        or not 1 <= len(runtime_plan["modules"]) <= _MAX_MODULES
        or type(module_values) is not dict
    ):
        _fail("Runtime plan or module namespace collection is invalid", "E0610")

    records = runtime_plan["modules"]
    if type(runtime_plan["root"]) is not dict or runtime_plan["root"] != records[-1]:
        _fail("Runtime plan root must be the final module", "E0610")

    seen = {}
    for record in records:
        _validate_module_record(record)
        name = record["name"]
        if name in seen:
            _fail("Runtime plan contains a duplicate package", "E0610")
        for dependency, required_version in record["dependencies"].items():
            loaded = seen.get(dependency)
            if loaded is None or loaded["version"] != required_version:
                _fail("Package dependency is missing, out of order, or has the wrong version", "E0612")
        seen[name] = record

    if set(module_values) != set(seen):
        _fail("Module namespaces must match the resolved package set exactly", "E0610")

    bound = {}
    for record in records:
        name = record["name"]
        values = module_values[name]
        if type(values) is not dict:
            _fail("Package export namespace must be an object", "E0611")
        declared = set(record["exports"])
        if set(values) != declared:
            _fail("Package export namespace does not match declared exports", "E0611")
        if any(type(key) is not str or not _IDENTIFIER.fullmatch(key) for key in values):
            _fail("Package export namespace contains an invalid symbol name", "E0611")
        dependencies = {
            dependency: bound[dependency]
            for dependency in record["dependencies"]
        }
        bound[name] = PackageModule(name, record["version"], values, dependencies)

    return ModuleEnvironment(bound)
