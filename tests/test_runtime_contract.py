import builtins
import unittest
from unittest.mock import patch

from thangix import parser as ast
import thangix.runtime as runtime_module

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.runtime import Interpreter, RuntimeErrorThangix


class RuntimeContractTests(unittest.TestCase):
    def execute(self, source, max_steps=100000):
        output = []
        program = Parser(Lexer(source).tokenize()).parse()
        Interpreter(output=output.append, max_steps=max_steps).run(program)
        return output

    def test_nested_function_captures_enclosing_local_scope(self):
        source = (
            "fn outer(value) {\n"
            "  fn inner(extra) { return value + extra }\n"
            "  return inner(3)\n"
            "}\n"
            "print(outer(4))"
        )
        self.assertEqual(self.execute(source), ["7"])

    def test_empty_while_loop_respects_execution_step_limit(self):
        program = Parser(Lexer("while true {}").tokenize()).parse()
        interpreter = Interpreter(output=lambda value: None, max_steps=20)

        with self.assertRaisesRegex(RuntimeErrorThangix, "Execution step limit exceeded") as caught:
            interpreter.run(program)

        self.assertEqual(caught.exception.code, "E2007")
        self.assertGreater(interpreter.steps, interpreter.max_steps)

    def test_execution_budget_is_reset_for_each_run(self):
        program = Parser(Lexer("print(1)").tokenize()).parse()
        output = []
        interpreter = Interpreter(output=output.append, max_steps=10)

        interpreter.run(program)
        first_run_steps = interpreter.steps
        interpreter.run(program)

        self.assertEqual(output, ["1", "1"])
        self.assertEqual(interpreter.steps, first_run_steps)

    def test_execution_budget_rejects_invalid_configuration(self):
        for value in (-1, 1.5, True, "100"):
            with self.subTest(max_steps=value):
                with self.assertRaisesRegex(ValueError, "non-negative integer"):
                    Interpreter(max_steps=value)

    def test_zero_execution_budget_rejects_first_step(self):
        program = Parser(Lexer("print(1)").tokenize()).parse()
        interpreter = Interpreter(output=lambda value: None, max_steps=0)

        with self.assertRaisesRegex(RuntimeErrorThangix, "Execution step limit exceeded") as caught:
            interpreter.run(program)

        self.assertEqual(caught.exception.code, "E2007")
        self.assertEqual(interpreter.steps, 1)

    def test_execution_budget_error_cannot_be_caught(self):
        program = Parser(Lexer("try { while true {} } catch (error) {}").tokenize()).parse()
        interpreter = Interpreter(output=lambda value: None, max_steps=20)

        with self.assertRaisesRegex(RuntimeErrorThangix, "Execution step limit exceeded") as caught:
            interpreter.run(program)

        self.assertEqual(caught.exception.code, "E2007")
        self.assertGreater(interpreter.steps, interpreter.max_steps)

    def test_loop_depth_is_restored_after_caught_throw(self):
        source = (
            'try { while true { throw "stop" } } '
            'catch (error) { print(error) }\n'
            "break"
        )
        program = Parser(Lexer(source).tokenize()).parse()
        interpreter = Interpreter(output=lambda value: None)

        with self.assertRaisesRegex(RuntimeErrorThangix, "only be used inside a loop") as caught:
            interpreter.run(program)

        self.assertEqual(caught.exception.code, "E2009")
        self.assertEqual(interpreter.loop_depth, 0)

    def test_call_depth_is_restored_after_caught_recursion_limit(self):
        source = (
            "fn recurse(n) { return recurse(n + 1) }\n"
            "fn add(a, b) { return a + b }\n"
            'try { recurse(0) } catch (error) { print("caught") }\n'
            "print(add(2, 3))"
        )
        self.assertEqual(self.execute(source), ["caught", "5"])



    def test_stringification_rejects_cyclic_arrays(self):
        source = "let values = [null]\nvalues[0] = values\nprint(values)"
        with self.assertRaisesRegex(RuntimeErrorThangix, "cyclic value") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E2007")

    def test_stringification_rejects_excessive_nesting(self):
        source = (
            "let value = []\n"
            "let index = 0\n"
            "while index < 101 {\n"
            "  value = [value]\n"
            "  index = index + 1\n"
            "}\n"
            "print(value)"
        )
        with self.assertRaisesRegex(RuntimeErrorThangix, "nesting exceeds 100") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E2007")

    def test_stringification_rejects_oversized_output(self):
        text = "x" * 500_000
        source = f'let values = ["{text}", "{text}"]\nprint(values)'
        with self.assertRaisesRegex(RuntimeErrorThangix, "Stringified value exceeds 1000000") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E2007")


    def test_integer_growth_is_limited(self):
        source = (
            "let value = 1\n"
            "let index = 0\n"
            "while index < 4096 {\n"
            "  value = value * 2\n"
            "  index = index + 1\n"
            "}\n"
            "print(value)"
        )
        with self.assertRaisesRegex(RuntimeErrorThangix, "Integer multiplication exceeds 4096-bit limit") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E2007")

    def test_float_overflow_is_rejected(self):
        source = (
            "let value = 1.0\n"
            "let index = 0\n"
            "while index < 400 {\n"
            "  value = value * 10.0\n"
            "  index = index + 1\n"
            "}\n"
            "print(value)"
        )
        with self.assertRaisesRegex(RuntimeErrorThangix, "must be finite") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E2007")

    def test_to_number_rejects_infinite_float(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "must be finite") as caught:
            self.execute('print(to_number("1e999"))')
        self.assertEqual(caught.exception.code, "E2007")


    def test_value_graph_rejects_oversized_integer(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "4096-bit limit") as caught:
            Interpreter._validate_value(1 << 4096)
        self.assertEqual(caught.exception.code, "E2007")

    def test_to_number_rejects_oversized_integer_text(self):
        source = 'print(to_number("' + ("9" * 1235) + '"))'
        with self.assertRaisesRegex(RuntimeErrorThangix, "1234 character limit") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E2007")



    def test_numeric_array_update_avoids_revalidating_the_entire_graph(self):
        class ScalarUpdateInterpreter(Interpreter):
            @classmethod
            def _validate_value(cls, value, additional_items=()):
                if isinstance(value, (list, dict)):
                    raise AssertionError("scalar replacement must not rescan the collection")
                return super()._validate_value(value, additional_items)

        interpreter = ScalarUpdateInterpreter(output=lambda value: None)
        interpreter.env.define("values", [1, 2, 3])
        interpreter.env.define("record", {"count": 1})
        program = Parser(Lexer('values[1] = 9\nrecord["count"] = 7').tokenize()).parse()

        interpreter.run(program)

        self.assertEqual(interpreter.env.get("values"), [1, 9, 3])
        self.assertEqual(interpreter.env.get("record"), {"count": 7})



    def test_ast_dispatch_preserves_supported_subclasses(self):
        class ExtendedBinary(ast.Binary):
            pass

        interpreter = Interpreter(output=lambda value: None)
        expression = ExtendedBinary(ast.Literal(4), "+", ast.Literal(5))

        self.assertEqual(interpreter.evaluate(expression), 9)


    def test_evaluate_caches_ast_node_type_once_per_node(self):
        interpreter = Interpreter(output=lambda value: None)
        expression = ast.Binary(ast.Literal(True), "and", ast.Literal(True))
        calls = 0

        def counted_type(value):
            nonlocal calls
            calls += 1
            return builtins.type(value)

        with patch.object(runtime_module, "type", counted_type, create=True):
            self.assertTrue(interpreter.evaluate(expression))

        self.assertLessEqual(calls, 7)

    def test_common_ast_dispatch_uses_fewer_type_checks(self):
        interpreter = Interpreter(output=lambda value: None)
        expression = ast.Binary(ast.Literal(1), "+", ast.Literal(2))
        calls = 0

        def counted_isinstance(value, classinfo):
            nonlocal calls
            calls += 1
            return builtins.isinstance(value, classinfo)

        with patch.object(runtime_module, "isinstance", counted_isinstance, create=True):
            self.assertEqual(interpreter.evaluate(expression), 3)

        self.assertLessEqual(calls, 4)

if __name__ == "__main__":
    unittest.main()
