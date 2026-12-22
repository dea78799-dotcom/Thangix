import hashlib
import unittest

from thangix.lexer import Lexer
from thangix.package_execution import (
    PackageExecutionError,
    execute_package_plan,
)
from thangix.package_modules import ModuleEnvironment
from thangix.package_source import compile_package_sources
from thangix.parser import Parser
from thangix.runtime import Interpreter, RuntimeErrorThangix


def make_package(name, version, source, *, exports, dependencies=None):
    path = "src/main.thx"
    files = {path: source.encode("utf-8")}
    manifest = {
        "schema_version": 1,
        "name": name,
        "version": version,
        "language": "thangix",
        "entry": path,
        "exports": list(exports),
        "dependencies": dict(dependencies or {}),
        "files": {
            path: "sha256:" + hashlib.sha256(files[path]).hexdigest(),
        },
    }
    compilation = compile_package_sources(manifest, files)
    record = {
        "name": name,
        "version": version,
        "entry": path,
        "exports": list(exports),
        "dependencies": dict(dependencies or {}),
        "files": files,
    }
    return record, compilation


def runtime_plan(records):
    return {"root": records[-1], "modules": records}


class PackageExecutionEngineTests(unittest.TestCase):
    def test_executes_dependency_first_and_links_exported_functions(self):
        dependency, dep_compilation = make_package(
            "acme/math",
            "1.0.0",
            "fn add(a, b) { return a + b }",
            exports=["add"],
        )
        root, root_compilation = make_package(
            "acme/app",
            "1.0.0",
            'import package "acme/math" as math\n'
            "fn run() { return math.add(20, 22) }",
            exports=["run"],
            dependencies={"acme/math": "1.0.0"},
        )

        modules = execute_package_plan(
            runtime_plan([dependency, root]),
            {"acme/math": dep_compilation, "acme/app": root_compilation},
        )
        output = []
        program = Parser(
            Lexer('import package "acme/app" as app\nprint(app.run())').tokenize()
        ).parse()
        Interpreter(output=output.append, package_modules=modules).run(program)

        self.assertEqual(output, ["42"])
        self.assertEqual(modules.names(), ("acme/math", "acme/app"))

    def test_package_cannot_import_transitive_dependency_unless_declared_directly(self):
        leaf, leaf_compilation = make_package(
            "acme/leaf", "1.0.0", "let VALUE = 7", exports=["VALUE"]
        )
        middle, middle_compilation = make_package(
            "acme/middle",
            "1.0.0",
            'import package "acme/leaf" as leaf\nfn read() { return leaf.VALUE }',
            exports=["read"],
        )
        root, root_compilation = make_package(
            "acme/root",
            "1.0.0",
            "fn run() { return 1 }",
            exports=["run"],
            dependencies={"acme/leaf": "1.0.0", "acme/middle": "1.0.0"},
        )

        with self.assertRaises(PackageExecutionError) as caught:
            execute_package_plan(
                runtime_plan([leaf, middle, root]),
                {
                    "acme/leaf": leaf_compilation,
                    "acme/middle": middle_compilation,
                    "acme/root": root_compilation,
                },
            )
        self.assertEqual(caught.exception.code, "E0632")

    def test_rejects_filesystem_standard_module_in_package_source(self):
        record, compilation = make_package(
            "acme/unsafe",
            "1.0.0",
            "import file\nfn run() { return 1 }",
            exports=["run"],
        )

        with self.assertRaises(PackageExecutionError) as caught:
            execute_package_plan(runtime_plan([record]), {"acme/unsafe": compilation})
        self.assertEqual(caught.exception.code, "E0630")

    def test_rejects_missing_compilation_for_runtime_package(self):
        record, _ = make_package(
            "acme/app", "1.0.0", "fn run() { return 1 }", exports=["run"]
        )

        with self.assertRaises(PackageExecutionError) as caught:
            execute_package_plan(runtime_plan([record]), {})
        self.assertEqual(caught.exception.code, "E0632")

    def test_rejects_compilation_that_does_not_match_runtime_payload(self):
        record, compilation = make_package(
            "acme/app", "1.0.0", "fn run() { return 1 }", exports=["run"]
        )
        record["files"]["src/main.thx"] = b"fn run() { return 2 }"

        with self.assertRaises(PackageExecutionError) as caught:
            execute_package_plan(runtime_plan([record]), {"acme/app": compilation})
        self.assertEqual(caught.exception.code, "E0633")

    def test_enforces_per_package_execution_step_budget(self):
        record, compilation = make_package(
            "acme/loop",
            "1.0.0",
            "while true { let value = 1 }\nfn run() { return 1 }",
            exports=["run"],
        )

        with self.assertRaises(PackageExecutionError) as caught:
            execute_package_plan(
                runtime_plan([record]),
                {"acme/loop": compilation},
                max_steps_per_package=8,
            )
        self.assertEqual(caught.exception.code, "E0631")

    def test_rejects_invalid_execution_budget(self):
        record, compilation = make_package(
            "acme/app", "1.0.0", "fn run() { return 1 }", exports=["run"]
        )

        with self.assertRaises(ValueError):
            execute_package_plan(
                runtime_plan([record]),
                {"acme/app": compilation},
                max_steps_per_package=True,
            )

    def test_package_exports_are_read_only_and_do_not_leak_private_names(self):
        record, compilation = make_package(
            "acme/lib",
            "1.0.0",
            "let PRIVATE = 9\nfn public_value() { return PRIVATE }",
            exports=["public_value"],
        )

        modules = execute_package_plan(
            runtime_plan([record]), {"acme/lib": compilation}
        )
        module = modules.get("acme/lib")
        self.assertEqual(module.export_names, ("public_value",))
        with self.assertRaises(KeyError):
            module.get("PRIVATE")


    def test_exported_function_keeps_its_defining_package_dependency_scope(self):
        leaf, leaf_compilation = make_package(
            "acme/leaf", "1.0.0", "let VALUE = 7", exports=["VALUE"]
        )
        middle, middle_compilation = make_package(
            "acme/middle",
            "1.0.0",
            'fn read() { import package "acme/leaf" as leaf\nreturn leaf.VALUE }',
            exports=["read"],
        )
        root, root_compilation = make_package(
            "acme/root",
            "1.0.0",
            'import package "acme/leaf" as leaf\n'
            'import package "acme/middle" as middle\n'
            "fn run() { return middle.read() }",
            exports=["run"],
            dependencies={"acme/leaf": "1.0.0", "acme/middle": "1.0.0"},
        )
        modules = execute_package_plan(
            runtime_plan([leaf, middle, root]),
            {
                "acme/leaf": leaf_compilation,
                "acme/middle": middle_compilation,
                "acme/root": root_compilation,
            },
        )
        program = Parser(
            Lexer('import package "acme/root" as root\nprint(root.run())').tokenize()
        ).parse()

        with self.assertRaises(RuntimeErrorThangix) as caught:
            Interpreter(package_modules=modules).run(program)
        self.assertEqual(caught.exception.code, "E2011")

    def test_exported_function_keeps_its_defining_standard_library_restrictions(self):
        middle, middle_compilation = make_package(
            "acme/middle",
            "1.0.0",
            "fn read() { import file\nreturn 1 }",
            exports=["read"],
        )
        root, root_compilation = make_package(
            "acme/root",
            "1.0.0",
            'import package "acme/middle" as middle\n'
            "fn run() { return middle.read() }",
            exports=["run"],
            dependencies={"acme/middle": "1.0.0"},
        )
        modules = execute_package_plan(
            runtime_plan([middle, root]),
            {"acme/middle": middle_compilation, "acme/root": root_compilation},
        )
        program = Parser(
            Lexer('import package "acme/root" as root\nprint(root.run())').tokenize()
        ).parse()

        with self.assertRaises(RuntimeErrorThangix) as caught:
            Interpreter(package_modules=modules).run(program)
        self.assertEqual(caught.exception.code, "E2012")



    def test_exported_struct_method_keeps_its_defining_standard_library_restrictions(self):
        library, library_compilation = make_package(
            "acme/library",
            "1.0.0",
            "struct Worker { fn read() { import file\nreturn 1 } }",
            exports=["Worker"],
        )
        root, root_compilation = make_package(
            "acme/root",
            "1.0.0",
            'import package "acme/library" as library\n'
            "fn run() { let worker = library.Worker()\nreturn worker.read() }",
            exports=["run"],
            dependencies={"acme/library": "1.0.0"},
        )
        modules = execute_package_plan(
            runtime_plan([library, root]),
            {"acme/library": library_compilation, "acme/root": root_compilation},
        )
        program = Parser(
            Lexer('import package "acme/root" as root\nprint(root.run())').tokenize()
        ).parse()

        with self.assertRaises(RuntimeErrorThangix) as caught:
            Interpreter(package_modules=modules).run(program)
        self.assertEqual(caught.exception.code, "E2012")



    def test_rejects_malformed_runtime_plan_without_leaking_python_type_errors(self):
        plan = {
            "root": {"name": "acme/broken"},
            "modules": [{"name": "acme/broken", "exports": None}],
        }
        with self.assertRaises(PackageExecutionError) as caught:
            execute_package_plan(plan, {})
        self.assertEqual(caught.exception.code, "E0632")



    def test_exported_function_keeps_package_step_budget_after_loading(self):
        record, compilation = make_package(
            "acme/loop",
            "1.0.0",
            "fn burn() { while true { let value = 1 } }",
            exports=["burn"],
        )
        modules = execute_package_plan(
            runtime_plan([record]),
            {"acme/loop": compilation},
            max_steps_per_package=40,
        )
        program = Parser(
            Lexer('import package "acme/loop" as app\napp.burn()').tokenize()
        ).parse()

        with self.assertRaises(RuntimeErrorThangix) as caught:
            Interpreter(max_steps=1_000_000, package_modules=modules).run(program)

        self.assertEqual(caught.exception.code, "E0631")

    def test_exported_struct_method_keeps_package_step_budget_after_loading(self):
        record, compilation = make_package(
            "acme/worker",
            "1.0.0",
            "struct Worker { fn burn() { while true { let value = 1 } } }",
            exports=["Worker"],
        )
        modules = execute_package_plan(
            runtime_plan([record]),
            {"acme/worker": compilation},
            max_steps_per_package=50,
        )
        program = Parser(
            Lexer('import package "acme/worker" as worker\nlet instance = worker.Worker()\ninstance.burn()').tokenize()
        ).parse()

        with self.assertRaises(RuntimeErrorThangix) as caught:
            Interpreter(max_steps=1_000_000, package_modules=modules).run(program)

        self.assertEqual(caught.exception.code, "E0631")

    def test_internal_module_export_keeps_package_step_budget_after_loading(self):
        from thangix.package_source import compile_package_sources

        path = "src/main.thx"
        helper_path = "src/helper.thx"
        sources = {
            path: 'import module "src/helper.thx" as helper\nfn burn() { return helper.burn() }',
            helper_path: "fn burn() { while true { let value = 1 } }",
        }
        files = {name: source.encode("utf-8") for name, source in sources.items()}
        manifest = {
            "schema_version": 1,
            "name": "acme/internal-loop",
            "version": "1.0.0",
            "language": "thangix",
            "entry": path,
            "exports": ["burn"],
            "dependencies": {},
            "files": {
                name: "sha256:" + hashlib.sha256(data).hexdigest()
                for name, data in files.items()
            },
        }
        compilation = compile_package_sources(manifest, files)
        record = {
            "name": "acme/internal-loop",
            "version": "1.0.0",
            "entry": path,
            "exports": ["burn"],
            "dependencies": {},
            "files": files,
        }
        modules = execute_package_plan(
            runtime_plan([record]),
            {"acme/internal-loop": compilation},
            max_steps_per_package=60,
        )
        program = Parser(
            Lexer('import package "acme/internal-loop" as app\napp.burn()').tokenize()
        ).parse()

        with self.assertRaises(RuntimeErrorThangix) as caught:
            Interpreter(max_steps=1_000_000, package_modules=modules).run(program)

        self.assertEqual(caught.exception.code, "E0631")


    def test_total_package_budget_is_shared_across_exported_calls_after_loading(self):
        first, first_compilation = make_package(
            "acme/first",
            "1.0.0",
            "fn run() { return 1 }",
            exports=["run"],
        )
        second, second_compilation = make_package(
            "acme/second",
            "1.0.0",
            "fn burn() { while true { let value = 1 } }",
            exports=["burn"],
        )
        modules = execute_package_plan(
            runtime_plan([first, second]),
            {"acme/first": first_compilation, "acme/second": second_compilation},
            max_steps_per_package=1_000,
            max_total_steps=20,
        )
        program = Parser(
            Lexer(
                'import package "acme/first" as first\\n'
                'import package "acme/second" as second\\n'
                "first.run()\\nsecond.burn()"
            ).tokenize()
        ).parse()

        with self.assertRaises(RuntimeErrorThangix) as caught:
            Interpreter(max_steps=1_000_000, package_modules=modules).run(program)

        self.assertEqual(caught.exception.code, "E0631")


if __name__ == "__main__":
    unittest.main()
