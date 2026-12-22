"""Execute verified package ASTs with bounded package and internal-module scopes."""

import hashlib

from .package_modules import (
    ModuleBindingError,
    ModuleEnvironment,
    PackageModule,
    bind_package_modules,
)
from .package_source import PackageSourceCompilation
from .runtime import ExecutionLimitError, Interpreter, RuntimeErrorThangix


SAFE_PACKAGE_STANDARD_MODULES = frozenset({
    "math", "string", "list", "random", "json", "collections",
})
_MAX_PACKAGE_STEPS = 1_000_000
_MAX_TOTAL_STEPS = 5_000_000


class PackageExecutionError(ValueError):
    """A stable package execution failure with package identity."""

    def __init__(self, message, *, code, package=None):
        super().__init__(message)
        self.code = code
        self.package = package
        self.hint = "Check the package dependency plan, source compilation, and execution budget."


def _fail(message, code, package=None):
    raise PackageExecutionError(message, code=code, package=package)


def _validate_budget(value, name, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError("{} must be an integer between 1 and {}".format(name, maximum))


def execute_package_plan(
    runtime_plan,
    compilations,
    *,
    output=print,
    input_fn=input,
    max_steps_per_package=100_000,
    max_total_steps=1_000_000,
    allowed_standard_modules=SAFE_PACKAGE_STANDARD_MODULES,
):
    """Execute dependency-first package ASTs and return their export environment.

    Internal modules are resolved only from verified compilation ASTs. Each
    module receives its own interpreter environment and only its declared
    internal imports plus the package's direct external dependencies.
    """
    _validate_budget(max_steps_per_package, "max_steps_per_package", _MAX_PACKAGE_STEPS)
    _validate_budget(max_total_steps, "max_total_steps", _MAX_TOTAL_STEPS)
    if (
        not isinstance(allowed_standard_modules, (set, frozenset, tuple, list))
        or any(type(name) is not str for name in allowed_standard_modules)
    ):
        raise ValueError("allowed_standard_modules must be a collection of module names")
    allowed = frozenset(allowed_standard_modules)

    if type(runtime_plan) is not dict or type(runtime_plan.get("modules")) is not list:
        _fail("Runtime package plan is invalid", "E0632")
    records = runtime_plan["modules"]
    try:
        placeholders = {
            record.get("name"): {name: None for name in record.get("exports", [])}
            for record in records
            if type(record) is dict and type(record.get("name")) is str
        }
        bind_package_modules(runtime_plan, placeholders)
    except (ModuleBindingError, AttributeError, KeyError, TypeError, ValueError):
        _fail("Runtime package plan failed structural or dependency validation", "E0632")

    expected_names = {record["name"] for record in records}
    if type(compilations) is not dict or set(compilations) != expected_names:
        _fail("Compiled package set does not match the runtime plan", "E0632")

    modules = {}
    total_steps = 0
    for record in records:
        name = record["name"]
        compilation = compilations[name]
        if not isinstance(compilation, PackageSourceCompilation):
            _fail("Package source compilation record is invalid", "E0632", name)
        if (
            compilation.name != name
            or compilation.version != record["version"]
            or compilation.entry_path != record["entry"]
            or set(compilation.exports) != set(record["exports"])
        ):
            _fail("Compiled package identity or exports do not match the runtime plan", "E0632", name)

        files = record["files"]
        if type(files) is not dict:
            _fail("Runtime package file payload is invalid", "E0632", name)
        expected_digests = {
            path: "sha256:" + hashlib.sha256(data).hexdigest()
            for path, data in files.items()
            if type(path) is str and type(data) is bytes
        }
        if len(expected_digests) != len(files) or dict(compilation.file_digests) != expected_digests:
            _fail("Compiled source does not match the runtime package payload", "E0633", name)

        forbidden_imports = sorted(set(compilation.imports) - allowed)
        if forbidden_imports:
            _fail(
                "Package imports a standard module not permitted by this execution profile: "
                + ", ".join(forbidden_imports),
                "E0630", name,
            )

        dependencies = {
            dependency: modules[dependency]
            for dependency in record["dependencies"]
        }
        internal_namespaces = {}
        entry_interpreter = None
        package_steps = 0

        for path in compilation.module_order:
            remaining_package = max_steps_per_package - package_steps
            remaining_total = max_total_steps - total_steps
            if remaining_package <= 0:
                _fail("Per-package execution step budget exceeded", "E0631", name)
            if remaining_total <= 0:
                _fail("Total package execution budget exceeded", "E0631", name)
            budget = min(remaining_package, remaining_total)
            internal_imports = {
                target: internal_namespaces[target]
                for target, _alias in compilation.module_imports[path]
            }
            interpreter = Interpreter(
                output=output,
                input_fn=input_fn,
                max_steps=budget,
                package_modules=ModuleEnvironment(dependencies),
                allowed_standard_modules=allowed,
                internal_modules=internal_imports,
            )
            try:
                interpreter.run(compilation.sources[path])
            except ExecutionLimitError:
                _fail("Package execution step budget exceeded", "E0631", name)
            except RuntimeErrorThangix as error:
                if error.code == "E2011":
                    _fail("Package attempted to import an undeclared or unavailable dependency", "E0632", name)
                if error.code == "E2013":
                    _fail("Package attempted to import an unavailable internal module", "E0632", name)
                raise PackageExecutionError(
                    "Package '{}' failed during execution: {}".format(name, error),
                    code="E0634", package=name,
                ) from error
            except RecursionError:
                _fail("Package execution nesting limit exceeded", "E0631", name)

            package_steps += interpreter.steps
            total_steps += interpreter.steps
            if path == compilation.entry_path:
                entry_interpreter = interpreter
            else:
                exports = {
                    symbol: interpreter.env.values[symbol]
                    for symbol in compilation.module_declarations[path]
                    if symbol in interpreter.env.values
                }
                internal_namespaces[path] = PackageModule(
                    path, compilation.version, exports, {},
                )

        if entry_interpreter is None:
            _fail("Package entry module was not executed", "E0632", name)
        exports = {}
        for export_name in record["exports"]:
            if export_name not in entry_interpreter.env.values:
                _fail("Declared package export was not initialized", "E0632", name)
            exports[export_name] = entry_interpreter.env.values[export_name]
        modules[name] = PackageModule(
            name, record["version"], exports, dependencies,
        )

    return ModuleEnvironment(modules)
