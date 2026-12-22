import gc
import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.runtime import Interpreter, RuntimeErrorThangix


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


class TensorAllocationBudgetTests(unittest.TestCase):
    def make_interpreter(self, limit):
        return Interpreter(output=lambda value: None, max_tensor_bytes=limit)

    def test_budget_is_shared_across_runs_and_rejects_excess_live_storage(self):
        interpreter = self.make_interpreter(8)
        interpreter.run(parse('import tensor\nlet first = tensor.ones([2], "f32")'))

        with self.assertRaises(RuntimeErrorThangix) as caught:
            interpreter.run(parse('let second = tensor.ones([1], "f32")'))

        self.assertEqual(caught.exception.code, "E3015")

    def test_budget_is_isolated_between_interpreters(self):
        first = self.make_interpreter(8)
        second = self.make_interpreter(8)
        first.run(parse('import tensor\nlet value = tensor.ones([2], "f32")'))

        second.run(parse('import tensor\nlet value = tensor.ones([2], "f32")'))

    def test_released_tensor_storage_returns_to_budget(self):
        interpreter = self.make_interpreter(8)
        interpreter.run(parse('import tensor\nlet value = tensor.ones([2], "f32")'))
        interpreter.env.assign("value", None)
        gc.collect()

        interpreter.run(parse('let replacement = tensor.ones([2], "f32")'))

    def test_budget_limit_must_be_non_negative_integer(self):
        for invalid in (-1, True, 1.5):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    self.make_interpreter(invalid)


if __name__ == "__main__":
    unittest.main()
