import unittest

from thangix.lexer import Lexer
from thangix.package_modules import bind_package_modules
from thangix.parser import PackageImport, Parser
from thangix.runtime import Environment, Interpreter, RuntimeErrorThangix, ThangixFunction


def package_environment():
    source = Parser(Lexer("fn add(a, b) { return a + b }").tokenize()).parse()
    function = ThangixFunction(source.statements[0].statement, Environment())
    record = {
        "name": "acme/math",
        "version": "1.0.0",
        "entry": "src/main.thx",
        "exports": ["add", "PI"],
        "dependencies": {},
        "files": {"src/main.thx": b"verified source"},
    }
    plan = {"root": record, "modules": [record]}
    return bind_package_modules(plan, {
        "acme/math": {"add": function, "PI": 3.14159},
    })


class PackageInterpreterIntegrationTests(unittest.TestCase):
    def execute(self, source, package_modules=None):
        output = []
        program = Parser(Lexer(source).tokenize()).parse()
        Interpreter(output=output.append, package_modules=package_modules).run(program)
        return output

    def test_parser_builds_explicit_package_import_node(self):
        program = Parser(Lexer('import package "acme/math" as math').tokenize()).parse()
        statement = program.statements[0].statement

        self.assertIsInstance(statement, PackageImport)
        self.assertEqual(statement.name, "acme/math")
        self.assertEqual(statement.alias, "math")

    def test_package_import_exposes_only_bound_exports_and_calls_functions(self):
        output = self.execute(
            'import package "acme/math" as math\n'
            'print(math.add(2, 3))\n'
            'print(math.PI)',
            package_environment(),
        )

        self.assertEqual(output, ["5", "3.14159"])

    def test_standard_library_import_remains_unchanged(self):
        self.assertEqual(
            self.execute("import math\nprint(math.sqrt(81))"),
            ["9.0"],
        )

    def test_package_import_requires_explicit_host_environment(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import package "acme/math" as math')
        self.assertEqual(caught.exception.code, "E2011")

    def test_package_import_rejects_unbound_package_without_filesystem_fallback(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import package "../outside" as outside', package_environment())
        self.assertEqual(caught.exception.code, "E2011")

    def test_package_module_does_not_expose_undeclared_exports(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute(
                'import package "acme/math" as math\nprint(math.internal)',
                package_environment(),
            )
        self.assertEqual(caught.exception.code, "E2008")


if __name__ == "__main__":
    unittest.main()
