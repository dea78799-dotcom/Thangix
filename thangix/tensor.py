"""Dependency-free, contiguous CPU tensor primitives for Thangix."""

from array import array
from contextlib import contextmanager
from contextvars import ContextVar
import math
from operator import add, mul, sub, truediv
from threading import Lock
import weakref


MAX_TENSOR_RANK = 8
MAX_TENSOR_BYTES = 64 * 1024 * 1024
MAX_COMPUTE_OPERATIONS = 16_000_000
MAX_COLLECTION_ITEMS = 100_000
DEFAULT_MAX_INTERPRETER_TENSOR_BYTES = 128 * 1024 * 1024

_DTYPE_FORMATS = {
    "f32": ("f", 4),
    "f64": ("d", 8),
}


class TensorError(ValueError):
    """Raised when a tensor value or operation violates the v0.1 contract."""


class TensorAllocationBudget:
    """Tracks live Tensor storage owned by one interpreter."""

    def __init__(self, max_bytes=DEFAULT_MAX_INTERPRETER_TENSOR_BYTES):
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 0:
            raise ValueError("max_tensor_bytes must be a non-negative integer")
        self.max_bytes = max_bytes
        self._used_bytes = 0
        self._lock = Lock()

    @property
    def used_bytes(self):
        with self._lock:
            return self._used_bytes

    def reserve(self, size):
        with self._lock:
            if size > self.max_bytes - self._used_bytes:
                raise TensorError(
                    f"Live tensor storage exceeds the {self.max_bytes}-byte interpreter budget"
                )
            self._used_bytes += size

    def release(self, size):
        with self._lock:
            self._used_bytes -= size
            if self._used_bytes < 0:
                self._used_bytes = 0


_ACTIVE_ALLOCATION_BUDGET = ContextVar("thangix_tensor_allocation_budget", default=None)


@contextmanager
def tensor_allocation_budget(budget):
    token = _ACTIVE_ALLOCATION_BUDGET.set(budget)
    try:
        yield
    finally:
        _ACTIVE_ALLOCATION_BUDGET.reset(token)


class _TensorAllocationReservation:
    """A temporary budget reservation transferred to a Tensor on success."""

    __slots__ = ("budget", "size", "active")

    def __init__(self, budget, size):
        self.budget = budget
        self.size = size
        self.active = True
        budget.reserve(size)

    def commit(self, instance):
        weakref.finalize(instance, self.budget.release, self.size)
        self.active = False

    def release(self):
        if self.active:
            self.active = False
            self.budget.release(self.size)


@contextmanager
def _reserve_tensor_storage(shape, dtype):
    budget = _ACTIVE_ALLOCATION_BUDGET.get()
    if budget is None:
        yield None
        return

    _, itemsize = _dtype_info(dtype)
    _, count = _normalize_shape(shape, itemsize)
    reservation = _TensorAllocationReservation(budget, count * itemsize)
    try:
        yield reservation
    finally:
        reservation.release()


def _register_allocation(instance, reservation=None):
    if reservation is not None:
        reservation.commit(instance)
        return
    budget = _ACTIVE_ALLOCATION_BUDGET.get()
    if budget is not None:
        size = instance.numel * _DTYPE_FORMATS[instance._dtype][1]
        budget.reserve(size)
        weakref.finalize(instance, budget.release, size)


def _dtype_info(dtype):
    if type(dtype) is not str or dtype not in _DTYPE_FORMATS:
        raise TensorError("Unsupported tensor dtype; expected 'f32' or 'f64'")
    typecode, itemsize = _DTYPE_FORMATS[dtype]
    if array(typecode).itemsize != itemsize:
        raise TensorError(f"Platform does not provide the required {dtype} storage size")
    return typecode, itemsize


def _normalize_shape(shape, itemsize):
    if type(shape) not in (list, tuple):
        raise TensorError("Tensor shape must be a list or tuple of dimensions")
    if len(shape) > MAX_TENSOR_RANK:
        raise TensorError(f"Tensor rank exceeds the {MAX_TENSOR_RANK} limit")

    dimensions = []
    count = 1
    max_elements = MAX_TENSOR_BYTES // itemsize
    for dimension in shape:
        if type(dimension) is not int:
            raise TensorError("Tensor dimension must be an integer")
        if dimension < 0:
            raise TensorError("Tensor dimensions must be non-negative")
        if dimension > max_elements:
            raise TensorError("Tensor allocation exceeds the 64 MiB byte limit")
        dimensions.append(dimension)
        count *= dimension
        if count > max_elements:
            raise TensorError("Tensor allocation exceeds the 64 MiB byte limit")
    return tuple(dimensions), count


def _pack_values(values, typecode, dtype):
    packed = array(typecode)
    try:
        for value in values:
            if type(value) not in (int, float):
                raise TensorError("Tensor values must be numeric and cannot be booleans")
            if not math.isfinite(value):
                raise TensorError("Tensor values must be finite")
            packed.append(value)
            if not math.isfinite(packed[-1]):
                raise TensorError(f"Value is outside the finite range of {dtype}")
    except (OverflowError, TypeError, ValueError) as error:
        if isinstance(error, TensorError):
            raise
        raise TensorError(f"Value cannot be represented as {dtype}") from None
    return packed


class Tensor:
    """A rank-limited, row-major, contiguous f32/f64 tensor."""

    __slots__ = ("_data", "_shape", "_dtype", "__weakref__")

    def __init__(self, data, shape, dtype):
        typecode, itemsize = _dtype_info(dtype)
        normalized_shape, expected_count = _normalize_shape(shape, itemsize)
        with _reserve_tensor_storage(normalized_shape, dtype) as reservation:
            packed = _pack_values(data, typecode, dtype)
            if len(packed) != expected_count:
                raise TensorError(
                    f"Tensor shape element count requires {expected_count} values, got {len(packed)}"
                )
            self._data = packed
            self._shape = normalized_shape
            self._dtype = dtype
            _register_allocation(self, reservation)

    @classmethod
    def _from_packed(cls, packed, shape, dtype, reservation=None):
        _, itemsize = _dtype_info(dtype)
        normalized_shape, expected_count = _normalize_shape(shape, itemsize)
        if len(packed) != expected_count:
            raise TensorError(
                f"Tensor shape requires {expected_count} values, got {len(packed)}"
            )
        instance = object.__new__(cls)
        instance._data = packed
        instance._shape = normalized_shape
        instance._dtype = dtype
        _register_allocation(instance, reservation)
        return instance

    @classmethod
    def from_flat(cls, values, shape, dtype):
        if type(values) not in (list, tuple, array):
            raise TensorError("Tensor values must be a flat list, tuple, or array")
        if any(type(value) in (list, tuple, array) for value in values):
            raise TensorError("Tensor values must be flat; nested values are not supported")
        return cls(values, shape, dtype)

    @classmethod
    def zeros(cls, shape, dtype):
        typecode, itemsize = _dtype_info(dtype)
        normalized_shape, count = _normalize_shape(shape, itemsize)
        with _reserve_tensor_storage(normalized_shape, dtype) as reservation:
            packed = array(typecode, [0.0]) * count
            return cls._from_packed(packed, normalized_shape, dtype, reservation)

    @classmethod
    def ones(cls, shape, dtype):
        typecode, itemsize = _dtype_info(dtype)
        normalized_shape, count = _normalize_shape(shape, itemsize)
        with _reserve_tensor_storage(normalized_shape, dtype) as reservation:
            packed = array(typecode, [1.0]) * count
            return cls._from_packed(packed, normalized_shape, dtype, reservation)

    @property
    def shape(self):
        return self._shape

    @property
    def dtype(self):
        return self._dtype

    @property
    def numel(self):
        return len(self._data)

    def to_list(self):
        if self.numel > MAX_COLLECTION_ITEMS:
            raise TensorError(
                f"Tensor conversion exceeds the {MAX_COLLECTION_ITEMS} item limit"
            )
        return list(self._data)

    def _require_compatible(self, other):
        if not isinstance(other, Tensor):
            raise TensorError("Tensor operation requires another tensor")
        if self._shape != other._shape:
            raise TensorError("Tensor operation requires matching shapes")
        if self._dtype != other._dtype:
            raise TensorError("Tensor operation requires matching dtypes")

    def _elementwise(self, other, operation, name):
        self._require_compatible(other)
        if self.numel > MAX_COMPUTE_OPERATIONS:
            raise TensorError("Tensor operation exceeds the compute budget")
        typecode = _DTYPE_FORMATS[self._dtype][0]
        with _reserve_tensor_storage(self._shape, self._dtype) as reservation:
            output = array(typecode)
            for left, right in zip(self._data, other._data):
                if name == "div" and right == 0:
                    raise TensorError("Tensor division by zero is not allowed")
                try:
                    result = operation(left, right)
                    if not math.isfinite(result):
                        raise TensorError(f"Tensor {name} produced a non-finite result")
                    output.append(result)
                except (OverflowError, ZeroDivisionError):
                    raise TensorError(f"Tensor {name} produced an invalid result") from None
                if not math.isfinite(output[-1]):
                    raise TensorError(f"Tensor {name} produced a non-finite result")
            return Tensor._from_packed(output, self._shape, self._dtype, reservation)

    def add(self, other):
        return self._elementwise(other, add, "add")

    def sub(self, other):
        return self._elementwise(other, sub, "sub")

    def mul(self, other):
        return self._elementwise(other, mul, "mul")

    def div(self, other):
        return self._elementwise(other, truediv, "div")

    def matmul(self, other):
        if not isinstance(other, Tensor):
            raise TensorError("Matrix multiplication requires another tensor")
        if len(self._shape) != 2 or len(other._shape) != 2:
            raise TensorError("Matrix multiplication requires rank-2 tensors")
        if self._dtype != other._dtype:
            raise TensorError("Matrix multiplication requires matching dtypes")

        rows, inner = self._shape
        other_inner, columns = other._shape
        if inner != other_inner:
            raise TensorError("Matrix multiplication dimensions do not match")
        _normalize_shape([rows, columns], _DTYPE_FORMATS[self._dtype][1])
        if rows * inner * columns > MAX_COMPUTE_OPERATIONS:
            raise TensorError("Matrix multiplication exceeds the compute budget")

        output_shape = [rows, columns]
        with _reserve_tensor_storage(output_shape, self._dtype) as reservation:
            output = array(_DTYPE_FORMATS[self._dtype][0])
            for row in range(rows):
                for column in range(columns):
                    total = 0.0
                    for index in range(inner):
                        total += (
                            self._data[row * inner + index]
                            * other._data[index * columns + column]
                        )
                        if not math.isfinite(total):
                            raise TensorError(
                                "Matrix multiplication produced a non-finite result"
                            )
                    try:
                        output.append(total)
                    except (OverflowError, ValueError):
                        raise TensorError(
                            "Matrix multiplication produced a non-finite result"
                        ) from None
                    if not math.isfinite(output[-1]):
                        raise TensorError(
                            "Matrix multiplication produced a non-finite result"
                        )
            return Tensor._from_packed(output, output_shape, self._dtype, reservation)

    def sum(self):
        if self.numel > MAX_COMPUTE_OPERATIONS:
            raise TensorError("Tensor sum exceeds the compute budget")
        total = 0.0
        for value in self._data:
            total += value
            if not math.isfinite(total):
                raise TensorError("Tensor sum produced a non-finite result")
        return Tensor.from_flat([total], [], self._dtype)

    def reshape(self, shape):
        _, count = _normalize_shape(shape, _DTYPE_FORMATS[self._dtype][1])
        if count != self.numel:
            raise TensorError(
                f"Reshape element count must remain {self.numel}, got {count}"
            )
        return Tensor.from_flat(self._data, shape, self._dtype)

    def transpose(self):
        if len(self._shape) != 2:
            raise TensorError("Transpose requires a rank-2 tensor")
        rows, columns = self._shape
        output_shape = [columns, rows]
        with _reserve_tensor_storage(output_shape, self._dtype) as reservation:
            output = array(_DTYPE_FORMATS[self._dtype][0])
            for column in range(columns):
                for row in range(rows):
                    output.append(self._data[row * columns + column])
            return Tensor._from_packed(output, output_shape, self._dtype, reservation)
