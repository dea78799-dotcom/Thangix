import unittest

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


    def test_closure_can_read_later_binding_after_initialization(self):
        source = (
            "fn read_value() { return value + 1 }\n"
            "let value = 7\n"
            "print(read_value())"
        )
        self.assertEqual(self.execute(source), ["8"])

    def test_closure_call_before_later_binding_initialization_fails_at_runtime(self):
        source = (
            "fn read_value() { return value + 1 }\n"
            "let result = read_value()\n"
            "let value = 7"
        )
        with self.assertRaisesRegex(RuntimeErrorThangix, "Undefined variable 'value'") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E2001")



    def test_builtin_push_rejects_aggregate_overflow_without_mutating_array(self):
        source = (
            "let values = range(60000)\n"
            "let extra = range(50000)\n"
            "try { push(values, extra) } catch (error) { print(len(values)) }"
        )
        self.assertEqual(self.execute(source), ["60000"])

    def test_list_push_rejects_aggregate_overflow_without_mutating_array(self):
        source = (
            "import list\n"
            "let values = range(60000)\n"
            "let extra = range(50000)\n"
            "try { list.push(values, extra) } catch (error) { print(len(values)) }"
        )
        self.assertEqual(self.execute(source), ["60000"])

    def test_index_assignment_rolls_back_after_aggregate_overflow(self):
        source = (
            "let values = range(60000)\n"
            "let extra = range(50000)\n"
            "try { values[0] = extra } catch (error) { print(values[0]) }\n"
            "print(len(values))"
        )
        self.assertEqual(self.execute(source), ["0", "60000"])


    def test_dictionary_assignment_rolls_back_after_aggregate_overflow(self):
        source = (
            "let original = range(60000)\n"
            "let extra = range(50000)\n"
            'let values = {"items": original, "backup": original}\n'
            'try { values["items"] = extra } catch (error) { print(len(values["items"])) }'
        )
        self.assertEqual(self.execute(source), ["60000"])

    def test_struct_field_assignment_rolls_back_after_aggregate_overflow(self):
        source = (
            "struct Box { items, backup }\n"
            "let box = Box()\n"
            "let original = range(60000)\n"
            "box.items = original\n"
            "box.backup = original\n"
            "let extra = range(50000)\n"
            "try { box.items = extra } catch (error) { print(len(box.items)) }"
        )
        self.assertEqual(self.execute(source), ["60000"])

if __name__ == "__main__":
    unittest.main()
