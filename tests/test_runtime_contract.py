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


if __name__ == "__main__":
    unittest.main()
