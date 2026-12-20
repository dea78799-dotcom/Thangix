"""Explicit Python-to-Rust bridge for the experimental THXB v1 runtime.

The native library path must be supplied explicitly. No library is searched for
or loaded implicitly from the current working directory.
"""
import ctypes
import os
from dataclasses import dataclass
from pathlib import Path

from .native_bytecode import encode_program
from .native_compiler import CompileError, compile_expression

ABI_VERSION = 1
DEFAULT_MAX_STEPS = 1_000_000
MAX_STEPS = 10_000_000
STATUS_ARITHMETIC_OVERFLOW = 13


class NativeExecutionError(RuntimeError):
    """The native library could not execute a compiled expression."""


class NativeOverflowError(NativeExecutionError):
    """The native VM reported checked i64 arithmetic overflow."""


@dataclass(frozen=True)
class CompatibleExecutionResult:
    value: object
    backend: str
    steps: int
    max_stack_depth: int


class _ExecutionResult(ctypes.Structure):
    _fields_ = [
        ("value_kind", ctypes.c_uint32),
        ("value_i64", ctypes.c_int64),
        ("steps", ctypes.c_uint64),
        ("max_stack_depth", ctypes.c_uint64),
    ]


def _load_library(library_path):
    path_value = library_path or os.environ.get("THANGIX_NATIVE_LIBRARY")
    if not path_value:
        raise NativeExecutionError(
            "Set THANGIX_NATIVE_LIBRARY or pass library_path explicitly"
        )
    path = Path(path_value).expanduser()
    if not path.is_file():
        raise NativeExecutionError(f"Native library does not exist: {path}")

    try:
        library = ctypes.CDLL(str(path.resolve()))
        library.thangix_abi_version.argtypes = ()
        library.thangix_abi_version.restype = ctypes.c_uint32
        if library.thangix_abi_version() != ABI_VERSION:
            raise NativeExecutionError("Unsupported Thangix native ABI version")

        execute = library.thangix_execute_bytecode_v1
        execute.argtypes = (
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_size_t,
            ctypes.c_uint64,
            ctypes.POINTER(_ExecutionResult),
        )
        execute.restype = ctypes.c_int32
    except (AttributeError, OSError) as error:
        raise NativeExecutionError(f"Unable to load Thangix native ABI: {error}") from None
    return library


def execute_expression(expression, *, library_path=None, max_steps=DEFAULT_MAX_STEPS):
    """Compile and execute one supported AST expression using the Rust VM."""
    if type(max_steps) is not int or not 1 <= max_steps <= MAX_STEPS:
        raise ValueError(f"max_steps must be an integer in [1, {MAX_STEPS}]")

    compiled = compile_expression(expression)
    bytecode = encode_program(compiled.instructions)
    library = _load_library(library_path)

    buffer_type = ctypes.c_uint8 * len(bytecode)
    buffer = buffer_type.from_buffer_copy(bytecode)
    result = _ExecutionResult()
    status = library.thangix_execute_bytecode_v1(
        buffer, len(bytecode), max_steps, ctypes.byref(result)
    )
    if status == STATUS_ARITHMETIC_OVERFLOW:
        raise NativeOverflowError("Native i64 arithmetic overflow")
    if status != 0:
        raise NativeExecutionError(f"Native execution failed with status {status}")

    if result.value_kind == 0:
        value = None
    elif result.value_kind == 1:
        value = result.value_i64
    elif result.value_kind == 2:
        value = bool(result.value_i64)
    else:
        raise NativeExecutionError("Native runtime returned an unknown value kind")

    return value, result.steps, result.max_stack_depth


def execute_expression_compatible(
    expression, *, interpreter=None, library_path=None, max_steps=DEFAULT_MAX_STEPS
):
    """Prefer Rust, falling back to Python only when compilation or i64 range prevents it.

    The accepted native subset contains only literals and pure unary/binary
    expressions. A native overflow therefore cannot have partially applied
    program side effects before Python evaluates the same AST.
    """
    try:
        value, steps, depth = execute_expression(
            expression, library_path=library_path, max_steps=max_steps
        )
        return CompatibleExecutionResult(value, "rust", steps, depth)
    except (CompileError, NativeOverflowError):
        if interpreter is None:
            from .runtime import Interpreter

            interpreter = Interpreter()
        value = interpreter.evaluate(expression)
        return CompatibleExecutionResult(value, "python", 0, 0)
