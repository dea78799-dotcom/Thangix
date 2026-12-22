import unittest

from thangix.package_modules import (
    ModuleBindingError,
    bind_package_modules,
)


def module(name, version, exports, dependencies=None):
    return {
        "name": name,
        "version": version,
        "entry": "src/main.thx",
        "exports": exports,
        "dependencies": dependencies or {},
        "files": {"src/main.thx": b"verified source"},
    }


class PackageModuleEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.math = module("ada/math", "1.2.0", ["add", "PI"])
        self.app = module("ada/app", "1.0.0", ["run"], {"ada/math": "1.2.0"})
        self.plan = {"root": self.app, "modules": [self.math, self.app]}
        self.values = {
            "ada/math": {"add": object(), "PI": 3.14159},
            "ada/app": {"run": object()},
        }

    def test_binds_only_declared_exports_and_direct_dependencies(self):
        environment = bind_package_modules(self.plan, self.values)
        app = environment.get("ada/app")
        math = environment.get("ada/math")

        self.assertEqual(app.export_names, ("run",))
        self.assertIs(app.get("run"), self.values["ada/app"]["run"])
        self.assertIs(app.dependencies["ada/math"], math)
        self.assertEqual(environment.names(), ("ada/math", "ada/app"))

    def test_rejects_missing_declared_export(self):
        values = {"ada/math": {"add": object()}, "ada/app": {"run": object()}}
        with self.assertRaises(ModuleBindingError) as caught:
            bind_package_modules(self.plan, values)
        self.assertEqual(caught.exception.code, "E0611")

    def test_rejects_undeclared_export_value(self):
        values = {
            "ada/math": {"add": object(), "PI": 3.14, "internal": object()},
            "ada/app": {"run": object()},
        }
        with self.assertRaises(ModuleBindingError) as caught:
            bind_package_modules(self.plan, values)
        self.assertEqual(caught.exception.code, "E0611")

    def test_rejects_namespace_for_unknown_package(self):
        values = dict(self.values, **{"other/pkg": {"x": 1}})
        with self.assertRaises(ModuleBindingError) as caught:
            bind_package_modules(self.plan, values)
        self.assertEqual(caught.exception.code, "E0610")

    def test_rejects_duplicate_package_in_plan(self):
        plan = {"root": self.app, "modules": [self.math, self.math, self.app]}
        with self.assertRaises(ModuleBindingError) as caught:
            bind_package_modules(plan, self.values)
        self.assertEqual(caught.exception.code, "E0610")

    def test_rejects_dependency_not_loaded_before_consumer(self):
        plan = {"root": self.math, "modules": [self.app, self.math]}
        with self.assertRaises(ModuleBindingError) as caught:
            bind_package_modules(plan, self.values)
        self.assertEqual(caught.exception.code, "E0612")

    def test_rejects_dependency_version_mismatch(self):
        app = module("ada/app", "1.0.0", ["run"], {"ada/math": "2.0.0"})
        plan = {"root": app, "modules": [self.math, app]}
        with self.assertRaises(ModuleBindingError) as caught:
            bind_package_modules(plan, self.values)
        self.assertEqual(caught.exception.code, "E0612")

    def test_rejects_root_that_is_not_last_module(self):
        plan = {"root": self.math, "modules": [self.math, self.app]}
        with self.assertRaises(ModuleBindingError) as caught:
            bind_package_modules(plan, self.values)
        self.assertEqual(caught.exception.code, "E0610")

    def test_module_exports_and_dependencies_are_read_only(self):
        environment = bind_package_modules(self.plan, self.values)
        app = environment.get("ada/app")
        with self.assertRaises(TypeError):
            app.exports["run"] = None
        with self.assertRaises(TypeError):
            app.dependencies["ada/other"] = app
        with self.assertRaises(AttributeError):
            app.version = "2.0.0"

    def test_unknown_export_lookup_fails(self):
        environment = bind_package_modules(self.plan, self.values)
        with self.assertRaises(KeyError):
            environment.get("ada/math").get("private_value")


if __name__ == "__main__":
    unittest.main()
