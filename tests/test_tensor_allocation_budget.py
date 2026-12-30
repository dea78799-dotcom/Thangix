import gc
import unittest
from unittest.mock import patch

from thangix.tensor import Tensor, TensorAllocationBudget, tensor_allocation_budget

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

    def test_budget_rejects_before_output_buffer_allocation(self):
        budget = TensorAllocationBudget(4)
        with tensor_allocation_budget(budget):
            first = Tensor.ones([1], "f32")
            output_buffer_allocations = []
            original_array = __import__("thangix.tensor", fromlist=["array"]).array

            def tracked_array(*args, **kwargs):
                if len(args) > 1 or "initializer" in kwargs:
                    output_buffer_allocations.append(args)
                return original_array(*args, **kwargs)

            with patch("thangix.tensor.array", side_effect=tracked_array):
                with self.assertRaisesRegex(ValueError, "interpreter budget"):
                    Tensor.ones([1], "f32")

            self.assertEqual(output_buffer_allocations, [])
            self.assertEqual(budget.used_bytes, 4)
            self.assertEqual(first.to_list(), [1.0])

    def test_failed_kernel_rolls_back_output_reservation(self):
        budget = TensorAllocationBudget(12)
        with tensor_allocation_budget(budget):
            left = Tensor.from_flat([1], [1], "f32")
            zero = Tensor.from_flat([0], [1], "f32")

            def fail_after_reservation(left_value, right_value):
                self.assertEqual(budget.used_bytes, 12)
                raise OverflowError

            with patch("thangix.tensor.mul", side_effect=fail_after_reservation):
                with self.assertRaisesRegex(ValueError, "invalid result"):
                    left.mul(zero)

            self.assertEqual(budget.used_bytes, 8)
            result = left.add(left)
            self.assertEqual(result.to_list(), [2.0])
            self.assertEqual(budget.used_bytes, 12)

    def test_budget_limit_must_be_non_negative_integer(self):
        for invalid in (-1, True, 1.5):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    self.make_interpreter(invalid)


if __name__ == "__main__":
    unittest.main()
