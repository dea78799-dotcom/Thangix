import tracemalloc
import unittest

from thangix.tensor import Tensor


class TensorBufferMemoryTests(unittest.TestCase):
    def _assert_bounded_temporary_memory(self, operation):
        tracemalloc.start()
        try:
            operation()
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        # A 400x400 f32 output buffer is about 0.64 MiB. This budget
        # leaves room for allocator overhead but catches a Python list
        # of 160,000 boxed float objects (several MiB).
        self.assertLess(
            peak,
            2 * 1024 * 1024,
            f"operation used {peak} bytes of temporary traced memory",
        )

    def test_elementwise_add_writes_without_large_python_list(self):
        left = Tensor.ones([400, 400], "f32")
        right = Tensor.ones([400, 400], "f32")

        self._assert_bounded_temporary_memory(lambda: left.add(right))

    def test_matmul_writes_without_large_python_list(self):
        left = Tensor.ones([400, 1], "f32")
        right = Tensor.ones([1, 400], "f32")

        self._assert_bounded_temporary_memory(lambda: left.matmul(right))

    def test_transpose_writes_without_large_python_list(self):
        value = Tensor.ones([400, 400], "f32")

        self._assert_bounded_temporary_memory(value.transpose)


if __name__ == "__main__":
    unittest.main()
