import unittest

from thangix.tensor import (
    MAX_COMPUTE_OPERATIONS,
    MAX_TENSOR_BYTES,
    MAX_TENSOR_RANK,
    Tensor,
    TensorError,
)


class TensorCoreTests(unittest.TestCase):
    def test_f32_round_trip_and_metadata(self):
        tensor = Tensor.from_flat([1, 2.5, -3], [3], "f32")

        self.assertEqual(tensor.shape, (3,))
        self.assertEqual(tensor.dtype, "f32")
        self.assertEqual(tensor.numel, 3)
        self.assertEqual(tensor.to_list(), [1.0, 2.5, -3.0])

    def test_f64_round_trip(self):
        tensor = Tensor.from_flat([1.0 / 3.0], [], "f64")

        self.assertEqual(tensor.shape, ())
        self.assertEqual(tensor.to_list(), [1.0 / 3.0])

    def test_scalar_shape_contains_one_element(self):
        tensor = Tensor.from_flat([7], [], "f32")

        self.assertEqual(tensor.numel, 1)
        self.assertEqual(tensor.to_list(), [7.0])

    def test_zero_sized_dimension_is_supported(self):
        tensor = Tensor.from_flat([], [2, 0, 3], "f32")

        self.assertEqual(tensor.shape, (2, 0, 3))
        self.assertEqual(tensor.numel, 0)
        self.assertEqual(tensor.to_list(), [])

    def test_zeros_and_ones(self):
        self.assertEqual(Tensor.zeros([2, 2], "f32").to_list(), [0.0] * 4)
        self.assertEqual(Tensor.ones([3], "f64").to_list(), [1.0] * 3)

    def test_rejects_unknown_dtype(self):
        with self.assertRaisesRegex(TensorError, "dtype"):
            Tensor.from_flat([1], [1], "i32")

    def test_rejects_boolean_dtype_argument(self):
        with self.assertRaises(TensorError):
            Tensor.from_flat([1], [1], True)

    def test_rejects_boolean_dimensions(self):
        with self.assertRaisesRegex(TensorError, "dimension"):
            Tensor.zeros([True], "f32")

    def test_rejects_negative_dimensions(self):
        with self.assertRaisesRegex(TensorError, "non-negative"):
            Tensor.zeros([-1, 2], "f32")

    def test_rejects_rank_above_limit(self):
        with self.assertRaisesRegex(TensorError, "rank"):
            Tensor.zeros([1] * (MAX_TENSOR_RANK + 1), "f32")

    def test_rejects_shape_value_count_mismatch(self):
        with self.assertRaisesRegex(TensorError, "element count"):
            Tensor.from_flat([1, 2], [3], "f32")

    def test_rejects_nested_values(self):
        with self.assertRaisesRegex(TensorError, "flat"):
            Tensor.from_flat([[1, 2]], [2], "f32")

    def test_rejects_boolean_values(self):
        with self.assertRaisesRegex(TensorError, "numeric"):
            Tensor.from_flat([True], [1], "f32")

    def test_rejects_non_finite_values(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                with self.assertRaisesRegex(TensorError, "finite"):
                    Tensor.from_flat([value], [1], "f64")

    def test_rejects_f32_conversion_overflow(self):
        with self.assertRaises(TensorError):
            Tensor.from_flat([1e100], [1], "f32")

    def test_rejects_allocation_above_byte_limit_before_allocating(self):
        with self.assertRaisesRegex(TensorError, "byte limit"):
            Tensor.zeros([MAX_TENSOR_BYTES // 4 + 1], "f32")

    def test_elementwise_add_sub_mul_div(self):
        left = Tensor.from_flat([8, 6], [2], "f64")
        right = Tensor.from_flat([2, 3], [2], "f64")

        self.assertEqual(left.add(right).to_list(), [10.0, 9.0])
        self.assertEqual(left.sub(right).to_list(), [6.0, 3.0])
        self.assertEqual(left.mul(right).to_list(), [16.0, 18.0])
        self.assertEqual(left.div(right).to_list(), [4.0, 2.0])

    def test_elementwise_operations_require_matching_shape_and_dtype(self):
        left = Tensor.from_flat([1, 2], [2], "f32")
        with self.assertRaisesRegex(TensorError, "shape"):
            left.add(Tensor.from_flat([1, 2], [1, 2], "f32"))
        with self.assertRaisesRegex(TensorError, "dtype"):
            left.add(Tensor.from_flat([1, 2], [2], "f64"))

    def test_division_by_zero_is_rejected(self):
        left = Tensor.from_flat([1], [1], "f32")
        right = Tensor.from_flat([0], [1], "f32")

        with self.assertRaisesRegex(TensorError, "zero"):
            left.div(right)

    def test_non_finite_operation_result_is_rejected(self):
        left = Tensor.from_flat([3e38], [1], "f32")
        with self.assertRaises(TensorError):
            left.mul(left)

    def test_matrix_multiplication(self):
        left = Tensor.from_flat([1, 2, 3, 4, 5, 6], [2, 3], "f64")
        right = Tensor.from_flat([7, 8, 9, 10, 11, 12], [3, 2], "f64")

        result = left.matmul(right)

        self.assertEqual(result.shape, (2, 2))
        self.assertEqual(result.to_list(), [58.0, 64.0, 139.0, 154.0])

    def test_matrix_multiplication_rejects_invalid_ranks_and_dimensions(self):
        matrix = Tensor.from_flat([1, 2, 3, 4], [2, 2], "f32")
        vector = Tensor.from_flat([1, 2], [2], "f32")
        mismatch = Tensor.from_flat([1, 2, 3], [3, 1], "f32")

        with self.assertRaisesRegex(TensorError, "rank"):
            vector.matmul(matrix)
        with self.assertRaisesRegex(TensorError, "dimensions"):
            matrix.matmul(mismatch)

    def test_sum_returns_scalar_tensor(self):
        tensor = Tensor.from_flat([1, 2, 3, 4], [2, 2], "f32")

        result = tensor.sum()

        self.assertEqual(result.shape, ())
        self.assertEqual(result.to_list(), [10.0])

    def test_reshape_preserves_values_and_checks_element_count(self):
        tensor = Tensor.from_flat([1, 2, 3, 4], [2, 2], "f64")

        reshaped = tensor.reshape([4])

        self.assertEqual(reshaped.shape, (4,))
        self.assertEqual(reshaped.to_list(), [1.0, 2.0, 3.0, 4.0])
        with self.assertRaisesRegex(TensorError, "element count"):
            tensor.reshape([3])

    def test_transpose_is_rank_two_and_returns_contiguous_values(self):
        tensor = Tensor.from_flat([1, 2, 3, 4, 5, 6], [2, 3], "f32")

        transposed = tensor.transpose()

        self.assertEqual(transposed.shape, (3, 2))
        self.assertEqual(transposed.to_list(), [1.0, 4.0, 2.0, 5.0, 3.0, 6.0])
        with self.assertRaisesRegex(TensorError, "rank"):
            Tensor.from_flat([1, 2], [2], "f32").transpose()

    def test_compute_budget_is_enforced_before_matrix_multiplication(self):
        left = Tensor.zeros([2000, 2000], "f32")
        right = Tensor.zeros([2000, 2000], "f32")

        with self.assertRaisesRegex(TensorError, "compute budget"):
            left.matmul(right)

    def test_matrix_multiplication_rejects_oversized_output_even_with_zero_inner_dimension(self):
        left = Tensor.zeros([MAX_TENSOR_BYTES // 4, 0], "f32")
        right = Tensor.zeros([0, 2], "f32")

        with self.assertRaisesRegex(TensorError, "byte limit"):
            left.matmul(right)

    def test_to_list_enforces_language_collection_limit(self):
        tensor = Tensor.zeros([100_001], "f32")

        with self.assertRaisesRegex(TensorError, "100000"):
            tensor.to_list()


if __name__ == "__main__":
    unittest.main()
