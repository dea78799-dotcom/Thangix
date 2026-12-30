import unittest

from thangix.cli import run_source
from thangix.runtime import RuntimeErrorThangix


class TensorStandardLibraryTests(unittest.TestCase):
    def execute(self, source):
        output = []
        run_source(source, output.append)
        return output

    def test_tensor_module_constructs_and_reports_metadata(self):
        self.assertEqual(
            self.execute(
                'import tensor\n'
                'let value = tensor.from_flat([1, 2, 3, 4], [2, 2], "f32")\n'
                'print(tensor.shape(value))\n'
                'print(tensor.dtype(value))\n'
                'print(tensor.to_list(value))'
            ),
            ["[2, 2]", "f32", "[1.0, 2.0, 3.0, 4.0]"],
        )

    def test_tensor_module_zeros_ones_and_elementwise_operations(self):
        self.assertEqual(
            self.execute(
                'import tensor\n'
                'let left = tensor.ones([2], "f64")\n'
                'let right = tensor.from_flat([2, 3], [2], "f64")\n'
                'print(tensor.to_list(tensor.add(left, right)))\n'
                'print(tensor.to_list(tensor.sub(right, left)))\n'
                'print(tensor.to_list(tensor.mul(left, right)))\n'
                'print(tensor.to_list(tensor.div(right, left)))\n'
                'print(tensor.to_list(tensor.zeros([2], "f32")))'
            ),
            [
                "[3.0, 4.0]", "[1.0, 2.0]", "[2.0, 3.0]",
                "[2.0, 3.0]", "[0.0, 0.0]",
            ],
        )

    def test_tensor_module_matmul_sum_reshape_and_transpose(self):
        self.assertEqual(
            self.execute(
                'import tensor\n'
                'let value = tensor.from_flat([1, 2, 3, 4, 5, 6], [2, 3], "f64")\n'
                'print(tensor.to_list(tensor.sum(value)))\n'
                'print(tensor.shape(tensor.reshape(value, [3, 2])))\n'
                'print(tensor.to_list(tensor.transpose(value)))\n'
                'let right = tensor.from_flat([7, 8, 9, 10, 11, 12], [3, 2], "f64")\n'
                'print(tensor.to_list(tensor.matmul(value, right)))'
            ),
            [
                "[21.0]", "[3, 2]", "[1.0, 4.0, 2.0, 5.0, 3.0, 6.0]",
                "[58.0, 64.0, 139.0, 154.0]",
            ],
        )

    def test_tensor_values_can_be_printed_without_exposing_storage(self):
        self.assertEqual(
            self.execute('import tensor\nlet value = tensor.ones([2], "f32")\nprint(value)'),
            ["<Tensor shape=(2,) dtype=f32>"],
        )

    def test_tensor_errors_are_normalized_with_source_location(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import tensor\ntensor.from_flat([1, 2], [3], "f32")')
        self.assertEqual(caught.exception.code, "E3015")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_tensor_module_rejects_non_tensor_operands(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import tensor\ntensor.sum([1, 2])')
        self.assertEqual(caught.exception.code, "E3003")

    def test_tensor_module_rejects_unknown_functions(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import tensor\ntensor.unknown()')
        self.assertEqual(caught.exception.code, "E3001")


if __name__ == "__main__":
    unittest.main()
