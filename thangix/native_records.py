"""Pure, bounded THXR v1 structured-record codec.

This module does not register schemas, invoke native code, or expose source syntax.
Schemas are immutable descriptors supplied by trusted embedding code.
"""
from dataclasses import dataclass
from types import MappingProxyType
import math
import re
import struct

from .native_bridge import MAX_NATIVE_BUFFER_BYTES, NativeBuffer


THXR_MAGIC = b"THXR"
THXR_FORMAT_MAJOR = 1
THXR_FORMAT_MINOR = 0
THXR_HEADER_SIZE = 20
MAX_RECORD_BYTES = MAX_NATIVE_BUFFER_BYTES
MAX_RECORD_FIELDS = 64
MAX_RECORD_STRING_BYTES = 65_536
MAX_RECORD_BYTES_FIELD = MAX_RECORD_BYTES - THXR_HEADER_SIZE - 4

_HEADER = struct.Struct("<4sHHIHHI")
_FIELD_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_SCHEMA_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")
_FIELD_TYPES = frozenset(("i32", "u32", "i64", "u64", "f32", "f64", "bool", "string", "bytes"))
_INTEGER_RANGES = {
    "i32": (-(2 ** 31), 2 ** 31 - 1),
    "u32": (0, 2 ** 32 - 1),
    "i64": (-(2 ** 63), 2 ** 63 - 1),
    "u64": (0, 2 ** 64 - 1),
}
_FIXED_FORMATS = {
    "i32": "<i",
    "u32": "<I",
    "i64": "<q",
    "u64": "<Q",
    "f32": "<f",
    "f64": "<d",
}


class NativeRecordError(ValueError):
    """A deterministic THXR validation or codec error."""

    def __init__(self, message, *, code="E3101"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class RecordField:
    name: str
    type_name: str
    max_length: int = None

    def __post_init__(self):
        if type(self.name) is not str or len(self.name) > 64 or not _FIELD_NAME.fullmatch(self.name):
            raise ValueError("record field name must be a valid identifier")
        if type(self.type_name) is not str or self.type_name not in _FIELD_TYPES:
            raise ValueError("unsupported THXR field type")
        if self.type_name in ("string", "bytes"):
            limit = MAX_RECORD_STRING_BYTES if self.type_name == "string" else MAX_RECORD_BYTES_FIELD
            if self.max_length is None:
                object.__setattr__(self, "max_length", limit)
            elif type(self.max_length) is not int or not 0 <= self.max_length <= limit:
                raise ValueError("record field maximum length is outside the supported range")
        elif self.max_length is not None:
            raise ValueError("max_length is valid only for string and bytes fields")


@dataclass(frozen=True, slots=True)
class RecordSchema:
    schema_id: int
    version: int
    name: str
    fields: tuple

    def __post_init__(self):
        if type(self.schema_id) is not int or not 1 <= self.schema_id <= 0xFFFFFFFF:
            raise ValueError("schema_id must be a nonzero u32")
        if type(self.version) is not int or not 1 <= self.version <= 0xFFFF:
            raise ValueError("schema version must be a nonzero u16")
        if type(self.name) is not str or len(self.name) > 128 or not _SCHEMA_NAME.fullmatch(self.name):
            raise ValueError("schema name must be a valid identifier")
        if type(self.fields) not in (tuple, list):
            raise ValueError("schema fields must be a tuple or list")
        if not 1 <= len(self.fields) <= MAX_RECORD_FIELDS:
            raise ValueError("schema must contain between 1 and 64 fields")
        fields = tuple(self.fields)
        if any(type(field) is not RecordField for field in fields):
            raise ValueError("schema fields must be RecordField instances")
        names = [field.name for field in fields]
        if len(set(names)) != len(names):
            raise ValueError("schema field names must be unique")
        object.__setattr__(self, "fields", fields)


_RECORD_TOKEN = object()


class NativeRecord:
    """Immutable decoded record bound to one immutable schema definition."""

    __slots__ = ("_schema", "_values", "_encoded_size")

    def __init__(self, schema, values, *, _token=None, encoded_size=None):
        if _token is not _RECORD_TOKEN or type(schema) is not RecordSchema:
            raise TypeError("NativeRecord instances are created by decode_record()")
        values = tuple(values)
        if len(values) != len(schema.fields):
            raise ValueError("record value count does not match schema")
        if type(encoded_size) is not int or not THXR_HEADER_SIZE <= encoded_size <= MAX_RECORD_BYTES:
            raise ValueError("decoded record size is invalid")
        object.__setattr__(self, "_schema", schema)
        object.__setattr__(self, "_values", values)
        object.__setattr__(self, "_encoded_size", encoded_size)

    def __setattr__(self, _name, _value):
        raise AttributeError("NativeRecord is immutable")

    @property
    def schema(self):
        return self._schema

    @property
    def schema_id(self):
        return self._schema.schema_id

    @property
    def version(self):
        return self._schema.version

    @property
    def encoded_size(self):
        """Canonical encoded size, retained for pre-allocation call-budget checks."""
        return self._encoded_size

    @property
    def values(self):
        return self._values

    def get(self, field_name):
        for field, value in zip(self._schema.fields, self._values):
            if field.name == field_name:
                return value
        raise KeyError(field_name)

    def items(self):
        return tuple((field.name, value) for field, value in zip(self._schema.fields, self._values))

    def __repr__(self):
        return f"<native record {self._schema.name} v{self._schema.version}>"


def _append_value(payload, field, value):
    kind = field.type_name
    if kind in _INTEGER_RANGES:
        if type(value) is not int:
            raise NativeRecordError(f"field '{field.name}' must be an integer")
        minimum, maximum = _INTEGER_RANGES[kind]
        if not minimum <= value <= maximum:
            raise NativeRecordError(f"field '{field.name}' is outside the {kind} range")
        encoded = struct.pack(_FIXED_FORMATS[kind], value)
        if len(payload) + len(encoded) > MAX_RECORD_BYTES:
            raise NativeRecordError("encoded record exceeds the 1 MiB limit")
        payload.extend(encoded)
        return
    if kind in ("f32", "f64"):
        if type(value) is not float or not math.isfinite(value):
            raise NativeRecordError(f"field '{field.name}' must be a finite {kind} value")
        try:
            encoded = struct.pack(_FIXED_FORMATS[kind], value)
        except (OverflowError, struct.error):
            raise NativeRecordError(f"field '{field.name}' is outside the {kind} range") from None
        rounded = struct.unpack(_FIXED_FORMATS[kind], encoded)[0]
        if not math.isfinite(rounded):
            raise NativeRecordError(f"field '{field.name}' is outside the {kind} range")
        encoded = bytes(len(encoded)) if rounded == 0.0 else encoded
        if len(payload) + len(encoded) > MAX_RECORD_BYTES:
            raise NativeRecordError("encoded record exceeds the 1 MiB limit")
        payload.extend(encoded)
        return
    if kind == "bool":
        if type(value) is not bool:
            raise NativeRecordError(f"field '{field.name}' must be a boolean")
        if len(payload) + 1 > MAX_RECORD_BYTES:
            raise NativeRecordError("encoded record exceeds the 1 MiB limit")
        payload.append(1 if value else 0)
        return
    if kind == "string":
        if type(value) is not str:
            raise NativeRecordError(f"field '{field.name}' must be a string")
        if len(value) > field.max_length:
            raise NativeRecordError(f"field '{field.name}' exceeds its UTF-8 byte limit")
        try:
            encoded = value.encode("utf-8", errors="strict")
        except UnicodeEncodeError:
            raise NativeRecordError(f"field '{field.name}' is not valid UTF-8 text") from None
        if len(encoded) > field.max_length:
            raise NativeRecordError(f"field '{field.name}' exceeds its UTF-8 byte limit")
        if len(payload) + 4 + len(encoded) > MAX_RECORD_BYTES:
            raise NativeRecordError("encoded record exceeds the 1 MiB limit")
        payload.extend(struct.pack("<I", len(encoded)))
        payload.extend(encoded)
        return
    if kind == "bytes":
        if type(value) is not bytes:
            raise NativeRecordError(f"field '{field.name}' must be immutable bytes")
        if len(value) > field.max_length:
            raise NativeRecordError(f"field '{field.name}' exceeds its byte limit")
        if len(payload) + 4 + len(value) > MAX_RECORD_BYTES:
            raise NativeRecordError("encoded record exceeds the 1 MiB limit")
        payload.extend(struct.pack("<I", len(value)))
        payload.extend(value)
        return
    raise NativeRecordError("unsupported THXR field type")


def encode_record(schema, values):
    """Encode schema-ordered values into a bounded, owned NativeBuffer."""
    if type(schema) is not RecordSchema:
        raise TypeError("encode_record requires a RecordSchema")
    if type(values) not in (tuple, list):
        raise TypeError("record values must be a tuple or list")
    if len(values) != len(schema.fields):
        raise NativeRecordError("record value count does not match schema")
    encoded = bytearray(THXR_HEADER_SIZE)
    for field, value in zip(schema.fields, values):
        _append_value(encoded, field, value)
    payload_length = len(encoded) - THXR_HEADER_SIZE
    _HEADER.pack_into(
        encoded,
        0,
        THXR_MAGIC,
        THXR_FORMAT_MAJOR,
        THXR_FORMAT_MINOR,
        schema.schema_id,
        schema.version,
        len(schema.fields),
        payload_length,
    )
    return NativeBuffer(encoded)


def _take(data, offset, size, field_name):
    end = offset + size
    if end > len(data):
        raise NativeRecordError(f"record field '{field_name}' is truncated")
    return data[offset:end], end


def _decode_value(field, data, offset):
    kind = field.type_name
    if kind in _FIXED_FORMATS:
        size = struct.calcsize(_FIXED_FORMATS[kind])
        raw, offset = _take(data, offset, size, field.name)
        if kind in ("f32", "f64"):
            bits = int.from_bytes(raw, "little")
            sign_bit = 1 << (size * 8 - 1)
            if bits & (sign_bit - 1) == 0 and bits & sign_bit:
                raise NativeRecordError(f"field '{field.name}' uses noncanonical negative zero")
            value = struct.unpack(_FIXED_FORMATS[kind], raw)[0]
            if not math.isfinite(value):
                raise NativeRecordError(f"field '{field.name}' contains a non-finite float")
            return value, offset
        return struct.unpack(_FIXED_FORMATS[kind], raw)[0], offset
    if kind == "bool":
        raw, offset = _take(data, offset, 1, field.name)
        if raw[0] not in (0, 1):
            raise NativeRecordError(f"field '{field.name}' contains an invalid boolean")
        return raw[0] == 1, offset
    if kind in ("string", "bytes"):
        raw_length, offset = _take(data, offset, 4, field.name)
        length = struct.unpack("<I", raw_length)[0]
        if length > field.max_length:
            raise NativeRecordError(f"field '{field.name}' exceeds its declared length limit")
        raw, offset = _take(data, offset, length, field.name)
        if kind == "bytes":
            return raw, offset
        try:
            return raw.decode("utf-8", errors="strict"), offset
        except UnicodeDecodeError:
            raise NativeRecordError(f"field '{field.name}' contains malformed UTF-8") from None
    raise NativeRecordError("unsupported THXR field type")


def decode_record(schema, encoded):
    """Validate and decode one exact THXR v1 record without partial results."""
    if type(schema) is not RecordSchema:
        raise TypeError("decode_record requires a RecordSchema")
    if type(encoded) is NativeBuffer:
        data = encoded.data
    elif type(encoded) is bytes:
        data = encoded
    else:
        raise TypeError("encoded record must be bytes or NativeBuffer")
    if len(data) < THXR_HEADER_SIZE:
        raise NativeRecordError("record is shorter than the THXR header")
    if len(data) > MAX_RECORD_BYTES:
        raise NativeRecordError("record exceeds the 1 MiB limit")
    magic, major, minor, schema_id, version, field_count, payload_length = _HEADER.unpack_from(data)
    if magic != THXR_MAGIC:
        raise NativeRecordError("record magic is invalid")
    if major != THXR_FORMAT_MAJOR or minor != THXR_FORMAT_MINOR:
        raise NativeRecordError("unsupported THXR format version")
    if schema_id == 0 or schema_id != schema.schema_id or version == 0 or version != schema.version:
        raise NativeRecordError("record schema ID or version does not match")
    if field_count != len(schema.fields):
        raise NativeRecordError("record field count does not match schema")
    if payload_length != len(data) - THXR_HEADER_SIZE:
        raise NativeRecordError("record payload length does not match input length")
    values = []
    offset = THXR_HEADER_SIZE
    for field in schema.fields:
        value, offset = _decode_value(field, data, offset)
        values.append(value)
    if offset != len(data):
        raise NativeRecordError("record contains trailing payload bytes")
    return NativeRecord(schema, values, _token=_RECORD_TOKEN, encoded_size=len(data))


@dataclass(frozen=True, slots=True)
class NativeRecordType:
    """Host-only NativeBridge signature reference to one exact schema version."""

    schema_id: int
    version: int

    def __post_init__(self):
        if type(self.schema_id) is not int or not 1 <= self.schema_id <= 0xFFFFFFFF:
            raise ValueError("record signature schema_id must be a nonzero u32")
        if type(self.version) is not int or not 1 <= self.version <= 0xFFFF:
            raise ValueError("record signature version must be a nonzero u16")


class RecordSchemaRegistry:
    """Immutable host-owned registry of exact schema ID/version pairs."""

    __slots__ = ("_schemas",)

    def __init__(self, schemas):
        if type(schemas) not in (tuple, list):
            raise TypeError("schema registry requires a tuple or list of RecordSchema values")
        registry = {}
        for schema in schemas:
            if type(schema) is not RecordSchema:
                raise TypeError("schema registry entries must be RecordSchema instances")
            key = (schema.schema_id, schema.version)
            if key in registry:
                raise ValueError("duplicate record schema ID/version registration")
            registry[key] = schema
        object.__setattr__(self, "_schemas", MappingProxyType(registry))

    def __setattr__(self, _name, _value):
        raise AttributeError("RecordSchemaRegistry is immutable")

    def resolve(self, schema_id, version):
        schema = self._schemas.get((schema_id, version))
        if schema is None:
            raise ValueError("record schema ID/version is not registered")
        return schema

    def __len__(self):
        return len(self._schemas)
