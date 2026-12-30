import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.runtime import (
    MAX_TOTAL_VALUE_ITEMS,
    Interpreter,
    RuntimeErrorThangix,
    _queue_comparisons,
)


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


    def test_equality_handles_separately_allocated_self_referential_arrays(self):
        source = (
            "let left = [null]\n"
            "left[0] = left\n"
            "let right = [null]\n"
            "right[0] = right\n"
            "print(left == right)\n"
            "print(left != right)"
        )
        self.assertEqual(self.execute(source), ["true", "false"])

    def test_equality_detects_differences_inside_cyclic_arrays(self):
        source = (
            "let left = [null, 1]\n"
            "left[0] = left\n"
            "let right = [null, 2]\n"
            "right[0] = right\n"
            "print(left == right)\n"
            "print(left != right)"
        )
        self.assertEqual(self.execute(source), ["false", "true"])


    def test_equality_handles_self_referential_dictionaries(self):
        source = (
            'let left = {"self": null, "value": 1}\n'
            'left["self"] = left\n'
            'let right = {"self": null, "value": 1}\n'
            'right["self"] = right\n'
            'print(left == right)\n'
            'print(left != right)\n'
            'right["value"] = 2\n'
            'print(left == right)\n'
            'print(left != right)'
        )
        self.assertEqual(
            self.execute(source),
            ["true", "false", "false", "true"],
        )

    def test_equality_handles_nested_array_dictionary_cycles(self):
        source = (
            "let left = [null]\n"
            'let left_map = {"items": left}\n'
            'left[0] = left_map\n'
            "let right = [null]\n"
            'let right_map = {"items": right}\n'
            'right[0] = right_map\n'
            "print(left == right)\n"
            "print(right == left)\n"
            "print(left != right)"
        )
        self.assertEqual(self.execute(source), ["true", "true", "false"])

    def test_equality_ignores_shared_reference_topology(self):
        source = (
            "let shared = [1]\n"
            "let left = [shared, shared]\n"
            "let right = [[1], [1]]\n"
            "print(left == right)\n"
            "print(right == left)\n"
            "print(left != right)\n"
            "print(right != left)"
        )
        self.assertEqual(
            self.execute(source),
            ["true", "true", "false", "false"],
        )


    def test_equality_preserves_python_scalar_semantics_inside_collections(self):
        source = (
            "print([1] == [1.0])\n"
            "print([1] != [1.0])\n"
            'print({"value": 1} == {"value": true})\n'
            'print({"value": 1} != {"value": true})'
        )
        self.assertEqual(
            self.execute(source),
            ["true", "false", "true", "false"],
        )

    def test_equality_short_circuits_identical_deep_collection(self):
        source = (
            "let head = [0]\n"
            "let cursor = head\n"
            "let index = 0\n"
            "while index < 300 {\n"
            "  let next = [0]\n"
            "  cursor[0] = next\n"
            "  cursor = next\n"
            "  index = index + 1\n"
            "}\n"
            "print(head == head)"
        )
        self.assertEqual(self.execute(source), ["true"])

    def test_equality_handles_cycles_with_different_periods(self):
        source = (
            "let left = [null, 0]\n"
            "let cursor = left\n"
            "let index = 0\n"
            "while index < 39 {\n"
            "  let next = [null, 0]\n"
            "  cursor[0] = next\n"
            "  cursor = next\n"
            "  index = index + 1\n"
            "}\n"
            "cursor[0] = left\n"
            "let right = [null, 0]\n"
            "let right_cursor = right\n"
            "let right_index = 0\n"
            "while right_index < 40 {\n"
            "  let next = [null, 0]\n"
            "  right_cursor[0] = next\n"
            "  right_cursor = next\n"
            "  right_index = right_index + 1\n"
            "}\n"
            "right_cursor[0] = right\n"
            "print(left == right)\n"
            "right_cursor[1] = 1\n"
            "print(left == right)"
        )
        self.assertEqual(self.execute(source), ["true", "false"])


    def test_equality_pending_limit_is_checked_before_appending(self):
        pending = [None] * MAX_TOTAL_VALUE_ITEMS

        with self.assertRaisesRegex(RuntimeErrorThangix, "pending comparison limit") as caught:
            _queue_comparisons(pending, [(1, 1)])

        self.assertEqual(caught.exception.code, "E2007")
        self.assertEqual(len(pending), MAX_TOTAL_VALUE_ITEMS)

if __name__ == "__main__":
    unittest.main()
