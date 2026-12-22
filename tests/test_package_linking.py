import hashlib
import unittest

from thangix.lexer import Lexer
from thangix.package_execution import PackageExecutionError, execute_package_plan
from thangix.package_source import (
    PackageSourceCompilationError,
    compile_package_sources,
)
from thangix.parser import ModuleImport, Parser
from thangix.runtime import Interpreter


def make_package(sources, *, exports):
    files = {path: source.encode("utf-8") for path, source in sources.items()}
    manifest = {
        "schema_version": 1,
        "name": "acme/app",
        "version": "1.0.0",
        "language": "thangix",
        "entry": "src/main.thx",
        "exports": list(exports),
        "dependencies": {},
        "files": {
            path: "sha256:" + hashlib.sha256(data).hexdigest()
            for path, data in files.items()
        },
    }
    record = {
        "name": "acme/app",
        "version": "1.0.0",
        "entry": "src/main.thx",
        "exports": list(exports),
        "dependencies": {},
        "files": files,
    }
    return manifest, files, record


class PackageMultiFileLinkingTests(unittest.TestCase):
    def test_parser_recognizes_explicit_internal_module_import(self):
        program = Parser(
            Lexer('import module "src/math.thx" as math').tokenize()
        ).parse()

        statement = program.statements[0].statement
        self.assertIsInstance(statement, ModuleImport)
        self.assertEqual(statement.path, "src/math.thx")
        self.assertEqual(statement.alias, "math")

    def test_compiler_builds_deterministic_dependency_first_module_order(self):
        manifest, files, _ = make_package(
            {
                "src/main.thx": 'import module "src/math.thx" as math\nfn run() { return math.add(20, 22) }',
                "src/math.thx": 'import module "src/constants.thx" as constants\nfn add(a, b) { return a + b + constants.ZERO }',
                "src/constants.thx": "let ZERO = 0",
            },
            exports=["run"],
        )

        compilation = compile_package_sources(manifest, files)

        self.assertEqual(
            compilation.module_order,
            ("src/constants.thx", "src/math.thx", "src/main.thx"),
        )
        self.assertEqual(
            compilation.module_imports["src/main.thx"],
            (("src/math.thx", "math"),),
        )

    def test_compiler_rejects_missing_internal_module(self):
        manifest, files, _ = make_package(
            {
                "src/main.thx": 'import module "src/missing.thx" as missing\nfn run() { return 1 }',
            },
            exports=["run"],
        )

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)
        self.assertEqual(caught.exception.code, "E0626")

    def test_compiler_rejects_circular_internal_module_imports(self):
        manifest, files, _ = make_package(
            {
                "src/main.thx": 'import module "src/a.thx" as a\nfn run() { return a.value() }',
                "src/a.thx": 'import module "src/b.thx" as b\nfn value() { return b.value() }',
                "src/b.thx": 'import module "src/a.thx" as a\nfn value() { return 1 }',
            },
            exports=["run"],
        )

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)
        self.assertEqual(caught.exception.code, "E0627")

    def test_compiler_rejects_duplicate_module_aliases(self):
        manifest, files, _ = make_package(
            {
                "src/main.thx": (
                    'import module "src/a.thx" as shared\n'
                    'import module "src/b.thx" as shared\n'
                    "fn run() { return 1 }"
                ),
                "src/a.thx": "let VALUE = 1",
                "src/b.thx": "let VALUE = 2",
            },
            exports=["run"],
        )

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)
        self.assertEqual(caught.exception.code, "E0628")

    def test_execution_links_multiple_internal_modules_without_exporting_them(self):
        manifest, files, record = make_package(
            {
                "src/main.thx": (
                    'import module "src/math.thx" as math\n'
                    "fn run() { return math.add(20, 22) }"
                ),
                "src/math.thx": (
                    'import module "src/constants.thx" as constants\n'
                    "fn add(a, b) { return a + b + constants.ZERO }"
                ),
                "src/constants.thx": "let ZERO = 0",
            },
            exports=["run"],
        )
        compilation = compile_package_sources(manifest, files)

        modules = execute_package_plan(
            {"root": record, "modules": [record]},
            {"acme/app": compilation},
        )
        output = []
        program = Parser(
            Lexer('import package "acme/app" as app\nprint(app.run())').tokenize()
        ).parse()
        Interpreter(output=output.append, package_modules=modules).run(program)

        self.assertEqual(output, ["42"])
        self.assertEqual(modules.get("acme/app").export_names, ("run",))

    def test_internal_module_private_names_do_not_become_package_exports(self):
        manifest, files, record = make_package(
            {
                "src/main.thx": (
                    'import module "src/helper.thx" as helper\n'
                    "fn run() { return helper.public_value() }"
                ),
                "src/helper.thx": (
                    "let PRIVATE = 9\n"
                    "fn public_value() { return PRIVATE }"
                ),
            },
            exports=["run"],
        )
        compilation = compile_package_sources(manifest, files)

        modules = execute_package_plan(
            {"root": record, "modules": [record]},
            {"acme/app": compilation},
        )

        self.assertEqual(modules.get("acme/app").export_names, ("run",))


    def test_unreferenced_source_files_are_not_executed(self):
        manifest, files, record = make_package(
            {
                "src/main.thx": "fn run() { return 42 }",
                "src/orphan.thx": 'import file\\nprint("must not run")',
            },
            exports=["run"],
        )
        compilation = compile_package_sources(manifest, files)
        output = []

        execute_package_plan(
            {"root": record, "modules": [record]},
            {"acme/app": compilation},
            output=output.append,
        )

        self.assertEqual(output, [])
        self.assertEqual(compilation.module_order, ("src/main.thx",))


    def test_package_step_budget_is_shared_across_internal_modules(self):
        manifest, files, record = make_package(
            {
                "src/main.thx": (
                    'import module "src/helper.thx" as helper\\n'
                    "fn run() { return helper.value() }"
                ),
                "src/helper.thx": (
                    "let FIRST = 1\\n"
                    "let SECOND = 2\\n"
                    "fn value() { return FIRST + SECOND }"
                ),
            },
            exports=["run"],
        )
        compilation = compile_package_sources(manifest, files)

        with self.assertRaises(PackageExecutionError) as caught:
            execute_package_plan(
                {"root": record, "modules": [record]},
                {"acme/app": compilation},
                max_steps_per_package=6,
            )

        self.assertEqual(caught.exception.code, "E0631")


    def test_internal_module_cannot_bypass_standard_library_restrictions(self):
        manifest, files, record = make_package(
            {
                "src/main.thx": (
                    'import module "src/helper.thx" as helper\\n'
                    "fn run() { return helper.value() }"
                ),
                "src/helper.thx": "import file\\nfn value() { return 1 }",
            },
            exports=["run"],
        )
        compilation = compile_package_sources(manifest, files)

        with self.assertRaises(PackageExecutionError) as caught:
            execute_package_plan(
                {"root": record, "modules": [record]},
                {"acme/app": compilation},
            )

        self.assertEqual(caught.exception.code, "E0630")


    def test_compiler_rejects_internal_alias_that_shadows_standard_import(self):
        manifest, files, _ = make_package(
            {
                "src/main.thx": (
                    "import math\\n"
                    'import module "src/helper.thx" as math\\n'
                    "fn run() { return 1 }"
                ),
                "src/helper.thx": "let VALUE = 1",
            },
            exports=["run"],
        )

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)

        self.assertEqual(caught.exception.code, "E0628")


    def test_internal_struct_method_retains_its_module_import_context(self):
        manifest, files, record = make_package(
            {
                "src/main.thx": (
                    'import module "src/worker.thx" as worker\\n'
                    "fn run() { let instance = worker.Worker()\\nreturn instance.value() }"
                ),
                "src/worker.thx": (
                    'import module "src/constants.thx" as constants\\n'
                    "struct Worker { fn value() { return constants.VALUE } }"
                ),
                "src/constants.thx": "let VALUE = 42",
            },
            exports=["run"],
        )
        compilation = compile_package_sources(manifest, files)

        modules = execute_package_plan(
            {"root": record, "modules": [record]},
            {"acme/app": compilation},
        )
        output = []
        program = Parser(
            Lexer('import package "acme/app" as app\\nprint(app.run())').tokenize()
        ).parse()
        Interpreter(output=output.append, package_modules=modules).run(program)

        self.assertEqual(output, ["42"])


if __name__ == "__main__":
    unittest.main()
