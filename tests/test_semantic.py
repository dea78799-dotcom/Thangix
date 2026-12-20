import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser, Variable, Let, Block
from thangix.semantic import SemanticAnalyzer, SemanticError, analyze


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


    def test_builtin_name_is_not_a_variable(self):
        program = Block([Let("f", Variable("print"))])

        with self.assertRaisesRegex(SemanticError, "Undefined name 'print'"):
            SemanticAnalyzer().analyze(program)

    def test_reusing_analyzer_does_not_leak_names_between_programs(self):
        analyzer = SemanticAnalyzer()
        analyzer.analyze(
            Parser(Lexer("let leaked = 1").tokenize()).parse()
        )

        program = Parser(Lexer("print(leaked)").tokenize()).parse()

        with self.assertRaisesRegex(SemanticError, "Undefined name 'leaked'"):
            analyzer.analyze(program)

    def test_undefined_variable_is_rejected_with_location(self):
        with self.assertRaises(SemanticError) as caught:
            self.check("print(missing)")
        self.assertEqual(caught.exception.code, "E5001")
        self.assertEqual((caught.exception.line, caught.exception.column), (1, 1))

    def test_builtin_function_cannot_be_assignment_target(self):
        with self.assertRaisesRegex(SemanticError, "Undefined name 'len'"):
            self.check("len = 1")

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

    def test_nested_function_can_capture_a_later_enclosing_binding(self):
        source = (
            "fn outer() {\n"
            "  if true {\n"
            "    fn inner() { return later }\n"
            "    let later = 7\n"
            "    return inner()\n"
            "  }\n"
            "}\n"
            "print(outer())"
        )
        self.check(source)

    def test_nested_function_can_reference_a_later_enclosing_function(self):
        source = (
            "fn outer() {\n"
            "  if true {\n"
            "    fn inner() { return later() }\n"
            "    fn later() { return 9 }\n"
            "    return inner()\n"
            "  }\n"
            "}\n"
            "print(outer())"
        )
        self.check(source)

    def test_nested_function_cannot_capture_sibling_branch_binding(self):
        source = (
            "fn outer() {\n"
            "  if true {\n"
            "    fn read() { return hidden }\n"
            "    return read()\n"
            "  } else {\n"
            "    let hidden = 4\n"
            "  }\n"
            "}\n"
            "print(outer())"
        )
        with self.assertRaisesRegex(SemanticError, "Undefined name 'hidden'"):
            self.check(source)

    def test_nested_function_does_not_escape_its_block_scope(self):
        source = "if true { fn inner() { return 1 } }\nprint(inner())"
        with self.assertRaisesRegex(SemanticError, "Undefined name 'inner'"):
            self.check(source)


    def test_deeply_nested_function_captures_later_outer_binding(self):
        source = (
            "fn outer() {\n"
            "  fn middle() {\n"
            "    if true {\n"
            "      fn inner() { return later }\n"
            "      return inner()\n"
            "    }\n"
            "  }\n"
            "  let later = 11\n"
            "  return middle()\n"
            "}\n"
            "print(outer())"
        )
        self.check(source)

    def test_nested_function_captures_for_loop_and_body_bindings(self):
        source = (
            "fn outer() {\n"
            "  for item in [3] {\n"
            "    fn read() { return item + later }\n"
            "    let later = 4\n"
            "    return read()\n"
            "  }\n"
            "}\n"
            "print(outer())"
        )
        self.check(source)

    def test_nested_function_captures_catch_binding(self):
        source = (
            "fn outer() {\n"
            '  try { throw "caught" } catch (error) {\n'
            "    fn read() { return error }\n"
            "    return read()\n"
            "  }\n"
            "}\n"
            "print(outer())"
        )
        self.check(source)

    def test_struct_method_captures_later_enclosing_binding(self):
        source = (
            "fn outer() {\n"
            "  struct Box { fn read() { return later } }\n"
            "  let later = 13\n"
            "  let box = Box()\n"
            "  return box.read()\n"
            "}\n"
            "print(outer())"
        )
        self.check(source)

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


    def test_builtin_names_cannot_be_redeclared(self):
        for source in (
            "let len = 1",
            "fn len(value) { return value }",
            "struct len {}",
        ):
            with self.subTest(source=source):
                with self.assertRaisesRegex(
                    SemanticError, "Cannot redefine builtin function"
                ) as caught:
                    self.check(source)
                self.assertEqual(caught.exception.code, "E5004")

    def test_builtin_names_can_be_shadowed_by_parameters(self):
        self.check("fn test(len) { print(len) }")

    def test_builtin_functions_still_work(self):
        self.check("print(len([1, 2, 3]))")




    def test_nested_mutually_recursive_functions_resolve_each_other(self):
        source = (
            "fn outer() {\n"
            "  if true {\n"
            "    fn is_even(n) {\n"
            "      if n == 0 { return true }\n"
            "      return is_odd(n - 1)\n"
            "    }\n"
            "    fn is_odd(n) {\n"
            "      if n == 0 { return false }\n"
            "      return is_even(n - 1)\n"
            "    }\n"
            "    return is_even(6)\n"
            "  }\n"
            "}\n"
            "print(outer())"
        )
        self.check(source)


if __name__ == "__main__":
    unittest.main()
