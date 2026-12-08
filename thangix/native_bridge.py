"""Capability-gated native function bridge.

This module deliberately does not load shared libraries. A trusted embedding host
registers fixed function identifiers and implements the adapter invocation.
"""
import math
import re
import struct
import threading


MAX_NATIVE_ARGUMENTS = 32
MAX_NATIVE_STRING_BYTES = 65_536
MAX_NATIVE_BUFFER_BYTES = 1_048_576
MAX_NATIVE_CALL_BYTES = 1_048_576
MAX_NATIVE_CALLS_PER_BRIDGE = 100_000

_NATIVE_TYPES = frozenset(("i32", "u32", "i64", "u64", "f32", "f64", "bool", "string", "bytes", "void"))
_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")
_INTEGER_RANGES = {
    "i32": (-(2 ** 31), 2 ** 31 - 1),
    "u32": (0, 2 ** 32 - 1),
    "i64": (-(2 ** 63), 2 ** 63 - 1),
    "u64": (0, 2 ** 64 - 1),
}


class NativeBuffer:
    """Immutable, owned bytes used at the NativeBridge boundary."""

    __slots__ = ("_data",)

    def __init__(self, data):
        if type(data) not in (bytes, bytearray, memoryview):
            raise TypeError("NativeBuffer requires bytes-like data")
        size = data.nbytes if isinstance(data, memoryview) else len(data)
        if size > MAX_NATIVE_BUFFER_BYTES:
            raise ValueError("native buffer exceeds the 1 MiB limit")
        object.__setattr__(self, "_data", bytes(data))

    def __setattr__(self, _name, _value):
        raise AttributeError("NativeBuffer is immutable")

    @property
    def data(self):
        return self._data

    @property
    def size(self):
        return len(self._data)

    def __repr__(self):
        return f"<native buffer: {self.size} bytes>"


class NativeBridgeError(Exception):
    def __init__(self, message, *, code="E3005", hint="Check the native host adapter and granted capabilities."):
        super().__init__(str(message))
        self.code = code
        self.hint = hint


def _validate_identifier(value, label):
    if type(value) is not str or not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{label} must be a valid registered identifier")
    return value


def _validate_type(type_name, *, allow_void):
    if type(type_name) is not str or type_name not in _NATIVE_TYPES:
        raise ValueError("unsupported native ABI type")
    if type_name == "void" and not allow_void:
        raise ValueError("void is not a valid native argument type")
    return type_name


def _validate_value(type_name, value, label):
    if type_name in _INTEGER_RANGES:
        if type(value) is not int:
            raise NativeBridgeError(f"{label} must be an integer (booleans are not integers)", code="E3003")
        minimum, maximum = _INTEGER_RANGES[type_name]
        if not minimum <= value <= maximum:
            raise NativeBridgeError(f"{label} is outside the {type_name} range", code="E3004")
        return value
    if type_name in ("f32", "f64"):
        if type(value) not in (int, float):
            raise NativeBridgeError(f"{label} must be a number", code="E3003")
        try:
            number = float(value)
        except OverflowError:
            raise NativeBridgeError(f"{label} is outside the {type_name} range", code="E3004") from None
        if not math.isfinite(number):
            raise NativeBridgeError(f"{label} must be finite", code="E3004")
        if type_name == "f32":
            try:
                number = struct.unpack("!f", struct.pack("!f", number))[0]
            except OverflowError:
                raise NativeBridgeError(f"{label} is outside the f32 range", code="E3004") from None
            if not math.isfinite(number):
                raise NativeBridgeError(f"{label} is outside the f32 range", code="E3004")
        return number
    if type_name == "bool":
        if type(value) is not bool:
            raise NativeBridgeError(f"{label} must be a boolean", code="E3003")
        return value
    if type_name == "string":
        if type(value) is not str:
            raise NativeBridgeError(f"{label} must be a string", code="E3003")
        try:
            size = len(value.encode("utf-8"))
        except UnicodeEncodeError:
            raise NativeBridgeError(f"{label} is not valid UTF-8 text", code="E3004") from None
        if size > MAX_NATIVE_STRING_BYTES:
            raise NativeBridgeError(f"{label} exceeds the 65536-byte UTF-8 limit", code="E3009")
        return value
    if type_name == "bytes":
        if type(value) is not NativeBuffer:
            raise NativeBridgeError(f"{label} must be a native buffer", code="E3003")
        return NativeBuffer(value.data)
    if type_name == "void":
        if value is not None:
            raise NativeBridgeError(f"{label} must not return a value", code="E3004")
        return None
    raise NativeBridgeError("Unsupported native ABI type", code="E3004")


class NativeBridge:
    """Invokes host-registered functions with validated scalar and owned-buffer signatures.

    functions maps a registered function ID to:
      {"arguments": ("i32", "i32"), "result": "i32", "capability": "native.math"}
    The host owns the registry and adapter. Thangix source cannot register symbols.
    """

    def __init__(self, adapter, functions, capabilities=(), schema_registry=None):
        if adapter is None or not callable(getattr(adapter, "invoke", None)):
            raise ValueError("adapter must provide invoke(function_id, arguments)")
        if type(functions) is not dict or not functions:
            raise ValueError("functions must be a non-empty trusted registration dictionary")
        try:
            granted = frozenset(capabilities)
        except TypeError:
            raise ValueError("capabilities must be an iterable of capability names") from None
        if any(type(item) is not str or not _IDENTIFIER.fullmatch(item) for item in granted):
            raise ValueError("invalid native capability name")

        from .native_records import NativeRecordType, RecordSchemaRegistry

        if schema_registry is not None and type(schema_registry) is not RecordSchemaRegistry:
            raise ValueError("schema_registry must be a trusted RecordSchemaRegistry")
        has_record_types = any(
            type(item) is NativeRecordType
            for definition in functions.values()
            if type(definition) is dict
            for item in (
                tuple(definition.get("arguments", ()))
                + (definition.get("result"),)
            )
        )
        if has_record_types and schema_registry is None:
            raise ValueError("record signatures require a host RecordSchemaRegistry")

        def normalize_type(type_spec, *, allow_void):
            if type(type_spec) is NativeRecordType:
                if schema_registry is None:
                    raise ValueError("record signatures require a host RecordSchemaRegistry")
                schema_registry.resolve(type_spec.schema_id, type_spec.version)
                return type_spec
            return _validate_type(type_spec, allow_void=allow_void)

        registry = {}
        for function_id, definition in functions.items():
            _validate_identifier(function_id, "function ID")
            if type(definition) is not dict or set(definition) != {"arguments", "result", "capability"}:
                raise ValueError("each native function needs arguments, result, and capability")
            argument_types = definition["arguments"]
            if type(argument_types) not in (tuple, list) or len(argument_types) > MAX_NATIVE_ARGUMENTS:
                raise ValueError("native function argument signature is invalid")
            normalized_arguments = tuple(normalize_type(item, allow_void=False) for item in argument_types)
            result_type = normalize_type(definition["result"], allow_void=True)
            capability = _validate_identifier(definition["capability"], "capability")
            registry[function_id] = (normalized_arguments, result_type, capability)

        self._adapter = adapter
        self._functions = registry
        self._capabilities = granted
        self._schema_registry = schema_registry
        self._calls = 0
        self._closed = False
        self._condition = threading.Condition()
        self._active_calls = 0

    @property
    def closed(self):
        with self._condition:
            return self._closed

    def close(self):
        """Reject future calls without closing the host-owned adapter."""
        with self._condition:
            self._closed = True
            while self._active_calls:
                self._condition.wait()

    @property
    def registered_functions(self):
        return tuple(self._functions)

    def call(self, function_id, arguments):
        with self._condition:
            if self._closed:
                raise NativeBridgeError(
                    "Native bridge is closed",
                    code="E3005",
                    hint="Create a new bridge from a trusted host adapter before making native calls.",
                )
        if type(function_id) is not str:
            raise NativeBridgeError("native.call() function ID must be a string", code="E3003")
        signature = self._functions.get(function_id)
        if signature is None:
            raise NativeBridgeError("Native function is not registered", code="E3001")
        argument_types, result_type, capability = signature
        if capability not in self._capabilities:
            raise NativeBridgeError(
                "Native capability is not granted: " + capability,
                code="E3005",
                hint="Grant only the capability required by this registered native function.",
            )
        if type(arguments) is not list:
            raise NativeBridgeError("native.call() arguments must be an array", code="E3003")
        if len(arguments) != len(argument_types):
            raise NativeBridgeError(
                f"Native function expects {len(argument_types)} argument(s), got {len(arguments)}",
                code="E3002",
            )
        from .native_records import (
            NativeRecord,
            NativeRecordType,
            NativeRecordError,
            decode_record,
            encode_record,
        )

        input_bytes = 0
        marshalled = []
        for index, (type_spec, value) in enumerate(zip(argument_types, arguments)):
            label = f"Argument {index + 1}"
            if type(type_spec) is NativeRecordType:
                schema = self._schema_registry.resolve(type_spec.schema_id, type_spec.version)
                if type(value) is not NativeRecord or value.schema is not schema:
                    raise NativeBridgeError(
                        f"{label} must be a decoded record matching its registered schema version",
                        code="E3003",
                    )
                try:
                    buffer = encode_record(schema, value.values)
                except NativeRecordError as error:
                    raise NativeBridgeError(str(error), code=error.code) from None
                input_bytes += buffer.size
                if input_bytes > MAX_NATIVE_CALL_BYTES:
                    raise NativeBridgeError("Native call input exceeds the 1 MiB aggregate byte limit", code="E3009")
                marshalled.append(buffer)
                continue
            if type_spec == "bytes" and type(value) is NativeBuffer:
                input_bytes += value.size
                if input_bytes > MAX_NATIVE_CALL_BYTES:
                    raise NativeBridgeError("Native call input exceeds the 1 MiB aggregate byte limit", code="E3009")
            marshalled.append(_validate_value(type_spec, value, label))
        with self._condition:
            if self._closed:
                raise NativeBridgeError(
                    "Native bridge is closed",
                    code="E3005",
                    hint="Create a new bridge from a trusted host adapter before making native calls.",
                )
            if self._calls >= MAX_NATIVE_CALLS_PER_BRIDGE:
                raise NativeBridgeError("Native call limit exceeded", code="E3009")
            self._calls += 1
            self._active_calls += 1
        try:
            try:
                result = self._adapter.invoke(function_id, tuple(marshalled))
            except Exception:
                raise NativeBridgeError(
                    "Native host adapter call failed",
                    code="E3005",
                    hint="Check the trusted host adapter and native library availability.",
                ) from None
            if type(result_type) is NativeRecordType:
                if type(result) is not NativeBuffer:
                    raise NativeBridgeError("Native record result must be an owned NativeBuffer", code="E3003")
                if input_bytes + result.size > MAX_NATIVE_CALL_BYTES:
                    raise NativeBridgeError("Native call input and output exceed the 1 MiB aggregate byte limit", code="E3009")
                schema = self._schema_registry.resolve(result_type.schema_id, result_type.version)
                try:
                    return decode_record(schema, result)
                except NativeRecordError as error:
                    raise NativeBridgeError(str(error), code=error.code) from None
            if result_type == "bytes" and type(result) is NativeBuffer and input_bytes + result.size > MAX_NATIVE_CALL_BYTES:
                raise NativeBridgeError("Native call input and output exceed the 1 MiB aggregate byte limit", code="E3009")
            return _validate_value(result_type, result, "Native result")
        finally:
            with self._condition:
                self._active_calls -= 1
                if self._active_calls == 0:
                    self._condition.notify_all()
