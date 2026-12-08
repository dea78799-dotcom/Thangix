import math
import struct
import unittest

from thangix.native_bridge import MAX_NATIVE_BUFFER_BYTES, NativeBuffer
from thangix.native_records import (
    MAX_RECORD_BYTES,
    MAX_RECORD_BYTES_FIELD,
    MAX_RECORD_FIELDS,
    MAX_RECORD_STRING_BYTES,
    NativeRecord,
    NativeRecordError,
    RecordField,
    RecordSchema,
    THXR_HEADER_SIZE,
    decode_record,
    encode_record,
)


class NativeRecordCodecTests(unittest.TestCase):
    def setUp(self):
        self.schema = RecordSchema(
            7,
            1,
            "sensor.reading",
            (
                RecordField("temperature", "f32"),
                RecordField("sensor_id", "u32"),
                RecordField("active", "bool"),
                RecordField("label", "string", 128),
                RecordField("raw", "bytes", 32),
            ),
        )

    def test_round_trip_all_supported_types(self):
        schema = RecordSchema(
            9, 2, "all.types",
            (
                RecordField("i32_value", "i32"),
                RecordField("u32_value", "u32"),
                RecordField("i64_value", "i64"),
                RecordField("u64_value", "u64"),
                RecordField("f32_value", "f32"),
                RecordField("f64_value", "f64"),
                RecordField("bool_value", "bool"),
                RecordField("text_value", "string"),
                RecordField("bytes_value", "bytes"),
            ),
        )
        values = (-2, 2**32 - 1, -(2**63), 2**64 - 1, 0.125, 3.25, True, "Thangix ✓", b"\x00\xff")
        decoded = decode_record(schema, encode_record(schema, values))
        self.assertEqual(decoded.schema, schema)
        self.assertEqual(decoded.values[:4], values[:4])
        self.assertAlmostEqual(decoded.values[4], values[4], places=6)
        self.assertEqual(decoded.values[5:], values[5:])

    def test_header_is_exact_twenty_byte_little_endian_layout(self):
        encoded = encode_record(self.schema, (12.5, 42, True, "sensor", b"\x00\xff")).data
        self.assertEqual(len(encoded[:THXR_HEADER_SIZE]), 20)
        self.assertEqual(encoded[:4], b"THXR")
        self.assertEqual(struct.unpack_from("<HHIHHI", encoded, 4), (1, 0, 7, 1, 5, len(encoded) - 20))

    def test_schema_order_is_preserved(self):
        record = decode_record(self.schema, encode_record(self.schema, (1.0, 5, False, "x", b"y")))
        self.assertEqual(record.items(), (
            ("temperature", 1.0), ("sensor_id", 5), ("active", False),
            ("label", "x"), ("raw", b"y"),
        ))

    def test_native_record_is_immutable(self):
        record = decode_record(self.schema, encode_record(self.schema, (1.0, 5, False, "x", b"y")))
        with self.assertRaises(AttributeError):
            record._values = ()
        with self.assertRaises(AttributeError):
            record.schema = None
        self.assertEqual(record.get("sensor_id"), 5)
        with self.assertRaises(KeyError):
            record.get("missing")

    def test_native_record_cannot_be_constructed_without_decoder(self):
        with self.assertRaises(TypeError):
            NativeRecord(self.schema, (1.0, 5, False, "x", b"y"))

    def test_encoder_returns_owned_native_buffer(self):
        encoded = encode_record(self.schema, (1.0, 5, False, "x", b"y"))
        self.assertIs(type(encoded), NativeBuffer)
        self.assertLessEqual(encoded.size, MAX_NATIVE_BUFFER_BYTES)

    def test_integer_boundaries_are_accepted(self):
        schema = RecordSchema(1, 1, "integer.edges", tuple(
            RecordField(name, kind) for name, kind in (
                ("a", "i32"), ("b", "u32"), ("c", "i64"), ("d", "u64")
            )
        ))
        values = (-(2**31), 2**32 - 1, -(2**63), 2**64 - 1)
        self.assertEqual(decode_record(schema, encode_record(schema, values)).values, values)

    def test_integer_overflow_and_boolean_as_integer_are_rejected(self):
        schema = RecordSchema(1, 1, "integer.one", (RecordField("value", "i32"),))
        for value in (True, 2**31, -(2**31) - 1, 1.0):
            with self.subTest(value=value), self.assertRaises(NativeRecordError):
                encode_record(schema, (value,))

    def test_float_values_must_be_finite_floats(self):
        schema = RecordSchema(1, 1, "float.one", (RecordField("value", "f64"),))
        for value in (1, float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value), self.assertRaises(NativeRecordError):
                encode_record(schema, (value,))

    def test_float_integer_coercion_is_rejected(self):
        schema = RecordSchema(1, 1, "float.one", (RecordField("value", "f64"),))
        with self.assertRaises(NativeRecordError):
            encode_record(schema, (1,))

    def test_negative_zero_is_canonicalized_during_encoding(self):
        for kind, fmt in (("f32", "<I"), ("f64", "<Q")):
            schema = RecordSchema(1, 1, "float.zero", (RecordField("value", kind),))
            encoded = encode_record(schema, (-0.0,)).data
            bits = struct.unpack_from(fmt, encoded, THXR_HEADER_SIZE)[0]
            self.assertEqual(bits, 0)
            decoded = decode_record(schema, encoded).values[0]
            self.assertEqual(math.copysign(1.0, decoded), 1.0)

    def test_float32_overflow_is_rejected(self):
        schema = RecordSchema(1, 1, "float32.one", (RecordField("value", "f32"),))
        with self.assertRaises(NativeRecordError):
            encode_record(schema, (1e39,))

    def test_invalid_boolean_byte_is_rejected(self):
        schema = RecordSchema(1, 1, "bool.one", (RecordField("value", "bool"),))
        encoded = bytearray(encode_record(schema, (True,)).data)
        encoded[THXR_HEADER_SIZE] = 2
        with self.assertRaises(NativeRecordError):
            decode_record(schema, bytes(encoded))

    def test_non_finite_float_encodings_are_rejected(self):
        for kind, raw in (("f32", struct.pack("<f", float("inf"))), ("f64", struct.pack("<d", float("nan")))):
            schema = RecordSchema(1, 1, "float.one", (RecordField("value", kind),))
            encoded = bytearray(encode_record(schema, (1.0,)).data)
            encoded[THXR_HEADER_SIZE:] = raw
            with self.subTest(kind=kind), self.assertRaises(NativeRecordError):
                decode_record(schema, bytes(encoded))

    def test_negative_zero_float_encodings_are_rejected(self):
        for kind, raw in (("f32", b"\x00\x00\x00\x80"), ("f64", b"\x00" * 7 + b"\x80")):
            schema = RecordSchema(1, 1, "float.one", (RecordField("value", kind),))
            encoded = bytearray(encode_record(schema, (1.0,)).data)
            encoded[THXR_HEADER_SIZE:] = raw
            with self.subTest(kind=kind), self.assertRaises(NativeRecordError):
                decode_record(schema, bytes(encoded))

    def test_strict_utf8_and_byte_lengths(self):
        schema = RecordSchema(1, 1, "text.one", (RecordField("value", "string", 4),))
        self.assertEqual(decode_record(schema, encode_record(schema, ("éé",))).values, ("éé",))
        with self.assertRaises(NativeRecordError):
            encode_record(schema, ("ééx",))
        encoded = bytearray(encode_record(schema, ("ok",)).data)
        encoded[THXR_HEADER_SIZE + 4:] = b"\xff"
        struct.pack_into("<I", encoded, THXR_HEADER_SIZE, 1)
        struct.pack_into("<I", encoded, 16, 5)
        with self.assertRaises(NativeRecordError):
            decode_record(schema, bytes(encoded))

    def test_unpaired_surrogate_is_rejected(self):
        schema = RecordSchema(1, 1, "text.one", (RecordField("value", "string"),))
        with self.assertRaises(NativeRecordError):
            encode_record(schema, ("\ud800",))

    def test_bytes_field_requires_immutable_bytes(self):
        schema = RecordSchema(1, 1, "bytes.one", (RecordField("value", "bytes", 4),))
        with self.assertRaises(NativeRecordError):
            encode_record(schema, (bytearray(b"x"),))
        with self.assertRaises(NativeRecordError):
            encode_record(schema, (b"12345",))
        self.assertEqual(decode_record(schema, encode_record(schema, (b"\x00\xff",))).values, (b"\x00\xff",))

    def test_string_field_default_limit_is_bounded(self):
        field = RecordField("text", "string")
        self.assertEqual(field.max_length, MAX_RECORD_STRING_BYTES)

    def test_oversized_string_is_rejected(self):
        schema = RecordSchema(1, 1, "text.one", (RecordField("value", "string"),))
        with self.assertRaises(NativeRecordError):
            encode_record(schema, ("x" * (MAX_RECORD_STRING_BYTES + 1),))

    def test_empty_variable_fields_round_trip(self):
        schema = RecordSchema(1, 1, "empty.fields", (
            RecordField("text", "string", 8),
            RecordField("data", "bytes", 8),
        ))
        self.assertEqual(decode_record(schema, encode_record(schema, ("", b""))).values, ("", b""))

    def test_record_exact_one_mib_limit_is_accepted(self):
        schema = RecordSchema(1, 1, "max.record", (RecordField("payload", "bytes"),))
        payload = b"x" * MAX_RECORD_BYTES_FIELD
        encoded = encode_record(schema, (payload,))
        self.assertEqual(encoded.size, MAX_RECORD_BYTES)
        self.assertEqual(decode_record(schema, encoded).values, (payload,))

    def test_record_over_one_mib_is_rejected_before_return(self):
        schema = RecordSchema(1, 1, "too.large", (
            RecordField("a", "bytes", MAX_RECORD_BYTES_FIELD),
            RecordField("b", "bytes", 1),
        ))
        with self.assertRaises(NativeRecordError):
            encode_record(schema, (b"x" * MAX_RECORD_BYTES_FIELD, b"y"))

    def test_short_header_is_rejected(self):
        with self.assertRaises(NativeRecordError):
            decode_record(self.schema, b"THXR")

    def test_input_over_one_mib_is_rejected(self):
        with self.assertRaises(NativeRecordError):
            decode_record(self.schema, b"x" * (MAX_RECORD_BYTES + 1))

    def test_wrong_magic_and_unsupported_format_versions_are_rejected(self):
        original = bytearray(encode_record(self.schema, (1.0, 5, False, "x", b"y")).data)
        bad_magic = bytearray(original)
        bad_magic[:4] = b"NOPE"
        bad_major = bytearray(original)
        struct.pack_into("<H", bad_major, 4, 2)
        bad_minor = bytearray(original)
        struct.pack_into("<H", bad_minor, 6, 1)
        for candidate in (bad_magic, bad_major, bad_minor):
            with self.subTest(candidate=bytes(candidate[:8])), self.assertRaises(NativeRecordError):
                decode_record(self.schema, bytes(candidate))

    def test_schema_id_version_and_field_count_must_match(self):
        original = bytearray(encode_record(self.schema, (1.0, 5, False, "x", b"y")).data)
        for offset, value, fmt in ((8, 8, "<I"), (12, 2, "<H"), (14, 4, "<H")):
            candidate = bytearray(original)
            struct.pack_into(fmt, candidate, offset, value)
            with self.subTest(offset=offset), self.assertRaises(NativeRecordError):
                decode_record(self.schema, bytes(candidate))

    def test_zero_schema_id_or_version_is_rejected(self):
        original = bytearray(encode_record(self.schema, (1.0, 5, False, "x", b"y")).data)
        for offset, fmt in ((8, "<I"), (12, "<H")):
            candidate = bytearray(original)
            struct.pack_into(fmt, candidate, offset, 0)
            with self.subTest(offset=offset), self.assertRaises(NativeRecordError):
                decode_record(self.schema, bytes(candidate))

    def test_payload_length_mismatch_and_trailing_bytes_are_rejected(self):
        original = encode_record(self.schema, (1.0, 5, False, "x", b"y")).data
        with self.assertRaises(NativeRecordError):
            decode_record(self.schema, original + b"\x00")
        candidate = bytearray(original)
        struct.pack_into("<I", candidate, 16, len(candidate))
        with self.assertRaises(NativeRecordError):
            decode_record(self.schema, bytes(candidate))

    def test_truncated_variable_field_is_rejected(self):
        schema = RecordSchema(1, 1, "text.one", (RecordField("value", "string"),))
        encoded = encode_record(schema, ("abc",)).data
        with self.assertRaises(NativeRecordError):
            decode_record(schema, encoded[:-1])

    def test_length_prefix_above_schema_limit_is_rejected(self):
        schema = RecordSchema(1, 1, "text.one", (RecordField("value", "string", 2),))
        encoded = bytearray(encode_record(schema, ("a",)).data)
        struct.pack_into("<I", encoded, THXR_HEADER_SIZE, 3)
        encoded.extend(b"abc")
        struct.pack_into("<I", encoded, 16, len(encoded) - THXR_HEADER_SIZE)
        with self.assertRaises(NativeRecordError):
            decode_record(schema, bytes(encoded))

    def test_decode_rejects_wrong_input_types(self):
        for value in (bytearray(b"x"), memoryview(b"x"), "THXR"):
            with self.subTest(value=type(value)), self.assertRaises(TypeError):
                decode_record(self.schema, value)

    def test_schema_rejects_invalid_ids_versions_fields_and_duplicates(self):
        valid = (RecordField("a", "i32"),)
        for args in (
            (0, 1, "valid", valid),
            (1, 0, "valid", valid),
            (1, 1, "valid", ()),
            (1, 1, "valid", tuple(RecordField(f"f{i}", "bool") for i in range(MAX_RECORD_FIELDS + 1))),
            (1, 1, "valid", (RecordField("same", "bool"), RecordField("same", "i32"))),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                RecordSchema(*args)

    def test_field_rejects_invalid_limits_and_types(self):
        for field in (
            ("x", "unknown", None),
            ("x", "i32", 1),
            ("x", "string", MAX_RECORD_STRING_BYTES + 1),
            ("x", "bytes", MAX_RECORD_BYTES_FIELD + 1),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                RecordField(*field)


if __name__ == "__main__":
    unittest.main()
