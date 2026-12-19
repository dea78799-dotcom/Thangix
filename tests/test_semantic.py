import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.semantic import SemanticError, analyze


class SemanticAnalyzerTests(unittest.TestCase):
    def check(self, source):
        return analyze(Parser(Lexer(source).tokenize()).parse())

    def test_valid_program_with_functions_structs_and_modules(self):
        source = (
            "import math\n"
            "fn add(a, b) { return a + b }\n"
            "struct Counter { value fn increment() { self.value = self.value + 1 } }\n"
            "let counter = Counter()\n"
            "counter.increment()\n"
            "print(add(math.pi, 2))"
        )
        self.check(source)

    def test_undefined_variable_is_rejected_with_location(self):
        with self.assertRaises(SemanticError) as caught:
            self.check("print(missing)")
        self.assertEqual(caught.exception.code, "E5001")
        self.assertEqual((caught.exception.line, caught.exception.column), (1, 1))

    def test_undefined_assignment_target_is_rejected(self):
        with self.assertRaisesRegex(SemanticError, "Undefined name 'missing'"):
            self.check("missing = 1")

    def test_unknown_standard_module_is_rejected(self):
        with self.assertRaises(SemanticError) as caught:
            self.check("import not_a_module")
        self.assertEqual(caught.exception.code, "E5003")

    def test_return_outside_function_is_rejected(self):
        with self.assertRaises(SemanticError) as caught:
            self.check("return 1")
        self.assertEqual(caught.exception.code, "E5002")

    def test_break_and_continue_outside_loop_are_rejected(self):
        for source in ("break", "continue"):
            with self.subTest(source=source):
                with self.assertRaises(SemanticError):
                    self.check(source)

    def test_loop_control_does_not_cross_function_boundary(self):
        with self.assertRaises(SemanticError):
            self.check("while true { fn invalid() { break } }")

    def test_loop_variable_is_scoped_to_loop(self):
        source = "for item in [1] { print(item) }\nprint(item)"
        with self.assertRaisesRegex(SemanticError, "Undefined name 'item'"):
            self.check(source)

    def test_branch_local_variable_does_not_escape(self):
        source = "if true { let local = 1 }\nprint(local)"
        with self.assertRaisesRegex(SemanticError, "Undefined name 'local'"):
            self.check(source)

    def test_function_parameters_and_recursive_name_resolve(self):
        self.check("fn factorial(n) { if n <= 1 { return 1 } return n * factorial(n - 1) }")

    def test_function_can_capture_a_later_outer_binding(self):
        self.check("fn read_value() { return value }\nlet value = 7\nprint(read_value())")

    def test_function_can_reference_a_later_function_declaration(self):
        self.check("fn first() { return second() }\nfn second() { return 2 }")

    def test_function_local_name_is_not_visible_outside(self):
        source = "fn build() { let local = 1 }\nprint(local)"
        with self.assertRaisesRegex(SemanticError, "Undefined name 'local'"):
            self.check(source)

    def test_catch_binding_is_scoped_to_catch_block(self):
        source = 'try { throw "x" } catch (error) { print(error) }\nprint(error)'
        with self.assertRaisesRegex(SemanticError, "Undefined name 'error'"):
            self.check(source)

    def test_builtin_functions_are_known(self):
        self.check('print(len(range(3)))')

    def test_semantic_analysis_does_not_execute_program(self):
        self.check('import file\nfile.write_text("marker", "not executed")')



    def test_nested_block_function_captures_its_lexical_scope(self):
        source = (
            "if true {\n"
            "    let value = 7\n"
            "    fn read_value() { return value }\n"
            "    print(read_value())\n"
            "}"
        )
        self.check(source)

    def test_nested_block_function_does_not_escape_its_scope(self):
        source = "if true { fn local() { return 1 } }\nlocal()"
        with self.assertRaisesRegex(SemanticError, "Undefined name 'local'"):
            self.check(source)

    def test_loop_variable_is_visible_in_nested_blocks_only(self):
        source = (
            "for item in [1] {\n"
            "    if true { print(item) }\n"
            "}\n"
            "print(item)"
        )
        with self.assertRaisesRegex(SemanticError, "Undefined name 'item'"):
            self.check(source)

    def test_break_and_continue_are_valid_in_nested_loops(self):
        self.check(
            "while true {\n"
            "    for item in [1] {\n"
            "        if item == 1 { continue }\n"
            "        break\n"
            "    }\n"
            "    break\n"
            "}"
        )

    def test_return_is_valid_inside_nested_loop_in_function(self):
        self.check("fn find() {\n    while true { return 1 }\n}")


if __name__ == "__main__":
    unittest.main()
