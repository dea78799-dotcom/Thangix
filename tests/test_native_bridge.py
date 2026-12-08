import threading
import time
import unittest

from thangix.cli import run_source
from thangix.native_bridge import MAX_NATIVE_BUFFER_BYTES, NativeBridge, NativeBridgeError, NativeBuffer
from thangix.runtime import RuntimeErrorThangix
from thangix.native_records import (
    NativeRecordType,
    RecordField,
    RecordSchema,
    RecordSchemaRegistry,
    decode_record,
    encode_record,
)


class FakeNativeAdapter:
    def __init__(self):
        self.calls = []

    def invoke(self, function_id, arguments):
        self.calls.append((function_id, arguments))
        if function_id == "math.add_i32":
            return arguments[0] + arguments[1]
        if function_id == "math.is_positive":
            return arguments[0] > 0
        if function_id == "text.echo":
            return arguments[0]
        if function_id == "bytes.echo":
            return arguments[0]
        return None


class BrokenNativeAdapter:
    def invoke(self, _function_id, _arguments):
        raise OSError("private host detail")


class NativeBridgeTests(unittest.TestCase):
    def make_bridge(self, adapter=None, capabilities=("native.math", "native.text", "native.bytes")):
        adapter = adapter or FakeNativeAdapter()
        functions = {
            "math.add_i32": {
                "arguments": ("i32", "i32"),
                "result": "i32",
                "capability": "native.math",
            },
            "math.is_positive": {
                "arguments": ("i64",),
                "result": "bool",
                "capability": "native.math",
            },
            "text.echo": {
                "arguments": ("string",),
                "result": "string",
                "capability": "native.text",
            },
            "bytes.echo": {
                "arguments": ("bytes",),
                "result": "bytes",
                "capability": "native.bytes",
            },
        }
        return NativeBridge(adapter, functions, capabilities), adapter

    def execute(self, source, bridge=None):
        output = []
        run_source(source, output=output.append, native_bridge=bridge)
        return output

    def test_language_can_call_host_registered_native_function(self):
        bridge, adapter = self.make_bridge()
        self.assertEqual(
            self.execute('import native\nprint(native.call("math.add_i32", [20, 22]))', bridge),
            ["42"],
        )
        self.assertEqual(adapter.calls, [("math.add_i32", (20, 22))])

    def test_native_call_requires_configured_bridge(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import native" + chr(10) + 'native.call("math.add_i32", [1, 2])')
        self.assertEqual(caught.exception.code, "E3005")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_unregistered_function_is_rejected(self):
        bridge, adapter = self.make_bridge()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import native\nnative.call("system.exec", [])', bridge)
        self.assertEqual(caught.exception.code, "E3001")
        self.assertEqual(adapter.calls, [])

    def test_missing_capability_is_rejected_before_adapter_call(self):
        bridge, adapter = self.make_bridge(capabilities=())
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import native" + chr(10) + 'native.call("math.add_i32", [1, 2])', bridge)
        self.assertEqual(caught.exception.code, "E3005")
        self.assertEqual(adapter.calls, [])

    def test_argument_count_is_checked(self):
        bridge, adapter = self.make_bridge()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import native\nnative.call("math.add_i32", [1])', bridge)
        self.assertEqual(caught.exception.code, "E3002")
        self.assertEqual(adapter.calls, [])

    def test_boolean_is_not_accepted_as_integer(self):
        bridge, adapter = self.make_bridge()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import native\nnative.call("math.add_i32", [true, 2])', bridge)
        self.assertEqual(caught.exception.code, "E3003")
        self.assertEqual(adapter.calls, [])

    def test_integer_width_is_enforced(self):
        bridge, adapter = self.make_bridge()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import native\nnative.call("math.add_i32", [2147483648, 1])', bridge)
        self.assertEqual(caught.exception.code, "E3004")
        self.assertEqual(adapter.calls, [])

    def test_native_result_type_is_validated(self):
        class InvalidResult:
            def invoke(self, _function_id, _arguments):
                return "not-an-integer"

        bridge, _ = self.make_bridge(adapter=InvalidResult())
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import native\nnative.call("math.add_i32", [1, 2])', bridge)
        self.assertEqual(caught.exception.code, "E3003")

    def test_non_finite_native_result_is_rejected(self):
        class InvalidResult:
            def invoke(self, _function_id, _arguments):
                return float("inf")

        functions = {
            "math.result": {
                "arguments": (),
                "result": "f64",
                "capability": "native.math",
            }
        }
        bridge = NativeBridge(InvalidResult(), functions, ("native.math",))
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("math.result", [])
        self.assertEqual(caught.exception.code, "E3004")

    def test_adapter_failure_is_normalized(self):
        bridge, _ = self.make_bridge(adapter=BrokenNativeAdapter())
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import native\nnative.call("math.add_i32", [1, 2])', bridge)
        self.assertEqual(caught.exception.code, "E3005")
        self.assertNotIn("private host detail", str(caught.exception))

    def test_native_string_limit_is_enforced(self):
        bridge, adapter = self.make_bridge()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import native\nnative.call("text.echo", ["' + ("x" * 65537) + '"])', bridge)
        self.assertEqual(caught.exception.code, "E3009")
        self.assertEqual(adapter.calls, [])

    def test_unsupported_abi_types_are_rejected_at_registration(self):
        functions = {
            "unsafe.pointer": {
                "arguments": ("pointer",),
                "result": "i64",
                "capability": "native.unsafe",
            }
        }
        with self.assertRaises(ValueError):
            NativeBridge(FakeNativeAdapter(), functions, ("native.unsafe",))

    def test_invalid_capability_is_rejected_at_registration(self):
        functions = {
            "math.add": {
                "arguments": ("i32", "i32"),
                "result": "i32",
                "capability": "not a capability",
            }
        }
        with self.assertRaises(ValueError):
            NativeBridge(FakeNativeAdapter(), functions, ())

    def test_close_is_idempotent_and_rejects_future_calls(self):
        bridge, adapter = self.make_bridge()
        self.assertFalse(bridge.closed)
        bridge.close()
        bridge.close()
        self.assertTrue(bridge.closed)
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("math.add_i32", [1, 2])
        self.assertEqual(caught.exception.code, "E3005")
        self.assertEqual(adapter.calls, [])

    def test_close_waits_for_calls_already_admitted(self):
        class BlockingAdapter:
            def __init__(self):
                self.started = threading.Event()
                self.release = threading.Event()

            def invoke(self, _function_id, _arguments):
                self.started.set()
                if not self.release.wait(2):
                    raise RuntimeError("test adapter timed out")
                return 7

        adapter = BlockingAdapter()
        bridge = NativeBridge(
            adapter,
            {
                "math.value": {
                    "arguments": (),
                    "result": "i32",
                    "capability": "native.math",
                }
            },
            ("native.math",),
        )
        call_result = []
        call_thread = threading.Thread(
            target=lambda: call_result.append(bridge.call("math.value", []))
        )
        call_thread.start()
        self.assertTrue(adapter.started.wait(1))

        close_started = threading.Event()
        close_finished = threading.Event()

        def close_bridge():
            close_started.set()
            bridge.close()
            close_finished.set()

        close_thread = threading.Thread(target=close_bridge)
        close_thread.start()
        self.assertTrue(close_started.wait(1))
        deadline = time.monotonic() + 1
        while not bridge.closed and time.monotonic() < deadline:
            time.sleep(0.001)
        self.assertTrue(bridge.closed)
        self.assertFalse(close_finished.is_set())

        adapter.release.set()
        call_thread.join(1)
        close_thread.join(1)
        self.assertFalse(call_thread.is_alive())
        self.assertFalse(close_thread.is_alive())
        self.assertEqual(call_result, [7])
        self.assertTrue(close_finished.is_set())

    def test_close_does_not_close_host_owned_adapter(self):
        class HostOwnedAdapter(FakeNativeAdapter):
            def __init__(self):
                super().__init__()
                self.closed = False

            def close(self):
                self.closed = True

        adapter = HostOwnedAdapter()
        bridge, _ = self.make_bridge(adapter=adapter)
        bridge.close()
        self.assertFalse(adapter.closed)

    def test_closed_bridge_is_reported_through_language_diagnostics(self):
        bridge, adapter = self.make_bridge()
        bridge.close()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import native" + chr(10) + 'native.call("math.add_i32", [1, 2])', bridge)
        self.assertEqual(caught.exception.code, "E3005")
        self.assertEqual(adapter.calls, [])

    def test_language_creates_and_reads_immutable_native_buffer(self):
        source = (
            "import native" + chr(10)
            + "let data = native.buffer_from_array([0, 1, 255])" + chr(10)
            + "print(native.buffer_length(data))" + chr(10)
            + "print(native.buffer_get(data, 2))" + chr(10)
            + "print(native.buffer_to_array(data))"
        )
        self.assertEqual(self.execute(source), ["3", "255", "[0, 1, 255]"])

    def test_language_passes_owned_buffer_through_native_bridge(self):
        bridge, adapter = self.make_bridge()
        source = (
            "import native" + chr(10)
            + "let data = native.buffer_from_array([10, 20, 30])" + chr(10)
            + "let result = native.call(\"bytes.echo\", [data])" + chr(10)
            + "print(native.buffer_to_array(result))"
        )
        self.assertEqual(self.execute(source, bridge), ["[10, 20, 30]"])
        self.assertEqual(adapter.calls[0][0], "bytes.echo")
        self.assertIs(type(adapter.calls[0][1][0]), NativeBuffer)

    def test_native_buffer_rejects_boolean_and_out_of_range_bytes(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import native" + chr(10) + "native.buffer_from_array([true])")
        self.assertEqual(caught.exception.code, "E3003")
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import native" + chr(10) + "native.buffer_from_array([256])")
        self.assertEqual(caught.exception.code, "E3004")

    def test_native_buffer_is_immutable_and_bounded(self):
        buffer = NativeBuffer(bytearray([1, 2, 3]))
        self.assertEqual(buffer.data, bytes([1, 2, 3]))
        with self.assertRaises(AttributeError):
            buffer._data = b"changed"
        with self.assertRaises(ValueError):
            NativeBuffer(b"x" * (MAX_NATIVE_BUFFER_BYTES + 1))

    def test_native_bridge_rejects_non_buffer_bytes_argument(self):
        functions = {
            "bytes.echo": {
                "arguments": ("bytes",),
                "result": "bytes",
                "capability": "native.bytes",
            }
        }
        bridge = NativeBridge(FakeNativeAdapter(), functions, ("native.bytes",))
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("bytes.echo", [b"not-a-native-buffer"])
        self.assertEqual(caught.exception.code, "E3003")

    def test_native_bridge_enforces_aggregate_input_byte_budget(self):
        class CountingAdapter:
            def __init__(self):
                self.called = False
            def invoke(self, _function_id, _arguments):
                self.called = True
                return None

        adapter = CountingAdapter()
        functions = {
            "bytes.combine": {
                "arguments": ("bytes", "bytes"),
                "result": "void",
                "capability": "native.bytes",
            }
        }
        bridge = NativeBridge(adapter, functions, ("native.bytes",))
        values = [NativeBuffer(b"a" * 600_000), NativeBuffer(b"b" * 600_000)]
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("bytes.combine", values)
        self.assertEqual(caught.exception.code, "E3009")
        self.assertFalse(adapter.called)

    def test_native_bridge_enforces_aggregate_input_output_byte_budget(self):
        class OutputAdapter:
            def invoke(self, _function_id, _arguments):
                return NativeBuffer(b"b" * 600_000)

        functions = {
            "bytes.transform": {
                "arguments": ("bytes",),
                "result": "bytes",
                "capability": "native.bytes",
            }
        }
        bridge = NativeBridge(OutputAdapter(), functions, ("native.bytes",))
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("bytes.transform", [NativeBuffer(b"a" * 600_000)])
        self.assertEqual(caught.exception.code, "E3009")

    def test_unknown_native_module_member_is_rejected(self):
        bridge, _ = self.make_bridge()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import native\nnative.load("libc.so")', bridge)
        self.assertEqual(caught.exception.code, "E3001")

    def make_record_schema(self, schema_id=41, version=1, limit=128):
        return RecordSchema(
            schema_id,
            version,
            "test.packet",
            (RecordField("payload", "bytes", limit), RecordField("sequence", "u32")),
        )

    def test_record_schema_registry_is_immutable_and_version_exact(self):
        schema = self.make_record_schema()
        registry = RecordSchemaRegistry((schema,))
        self.assertIs(registry.resolve(41, 1), schema)
        with self.assertRaises(ValueError):
            registry.resolve(41, 2)
        with self.assertRaises(ValueError):
            RecordSchemaRegistry((schema, schema))
        with self.assertRaises(AttributeError):
            registry._schemas = {}

    def test_record_signature_requires_registered_schema(self):
        schema = self.make_record_schema()
        functions = {
            "packet.echo": {
                "arguments": (NativeRecordType(41, 1),),
                "result": NativeRecordType(41, 1),
                "capability": "native.records",
            }
        }
        with self.assertRaises(ValueError):
            NativeBridge(FakeNativeAdapter(), functions, ("native.records",))
        with self.assertRaises(ValueError):
            NativeBridge(
                FakeNativeAdapter(),
                functions,
                ("native.records",),
                RecordSchemaRegistry(()),
            )

    def test_native_bridge_round_trips_schema_bound_records(self):
        schema = self.make_record_schema()
        registry = RecordSchemaRegistry((schema,))

        class RecordAdapter:
            def __init__(self):
                self.received = None

            def invoke(self, function_id, arguments):
                self.received = (function_id, arguments)
                return arguments[0]

        adapter = RecordAdapter()
        signature = NativeRecordType(41, 1)
        bridge = NativeBridge(
            adapter,
            {
                "packet.echo": {
                    "arguments": (signature,),
                    "result": signature,
                    "capability": "native.records",
                }
            },
            ("native.records",),
            registry,
        )
        original = decode_record(schema, encode_record(schema, (b"binary\\x00payload", 17)))
        result = bridge.call("packet.echo", [original])
        self.assertEqual(result.schema, schema)
        self.assertEqual(result.items(), original.items())
        self.assertEqual(adapter.received[0], "packet.echo")
        self.assertIs(type(adapter.received[1][0]), NativeBuffer)
        self.assertEqual(decode_record(schema, adapter.received[1][0]).items(), original.items())

    def test_native_bridge_rejects_record_from_another_schema_before_adapter(self):
        expected = self.make_record_schema(41, 1)
        other = self.make_record_schema(42, 1)
        class CountingAdapter:
            def __init__(self):
                self.called = False
            def invoke(self, _function_id, _arguments):
                self.called = True
                return None
        adapter = CountingAdapter()
        signature = NativeRecordType(41, 1)
        bridge = NativeBridge(
            adapter,
            {"packet.consume": {
                "arguments": (signature,),
                "result": "void",
                "capability": "native.records",
            }},
            ("native.records",),
            RecordSchemaRegistry((expected, other)),
        )
        wrong = decode_record(other, encode_record(other, (b"x", 1)))
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("packet.consume", [wrong])
        self.assertEqual(caught.exception.code, "E3003")
        self.assertFalse(adapter.called)

    def test_native_bridge_rejects_malformed_record_result(self):
        schema = self.make_record_schema()
        registry = RecordSchemaRegistry((schema,))
        signature = NativeRecordType(41, 1)
        class MalformedAdapter:
            def invoke(self, _function_id, _arguments):
                return NativeBuffer(b"not a THXR record")
        bridge = NativeBridge(
            MalformedAdapter(),
            {"packet.get": {
                "arguments": (),
                "result": signature,
                "capability": "native.records",
            }},
            ("native.records",),
            registry,
        )
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("packet.get", [])
        self.assertEqual(caught.exception.code, "E3101")

    def test_native_bridge_record_input_output_share_aggregate_budget(self):
        schema = self.make_record_schema(limit=700_000)
        registry = RecordSchemaRegistry((schema,))
        signature = NativeRecordType(41, 1)
        source = decode_record(schema, encode_record(schema, (b"a" * 600_000, 1)))
        class OversizedAdapter:
            def invoke(self, _function_id, _arguments):
                return encode_record(schema, (b"b" * 500_000, 2))
        bridge = NativeBridge(
            OversizedAdapter(),
            {"packet.transform": {
                "arguments": (signature,),
                "result": signature,
                "capability": "native.records",
            }},
            ("native.records",),
            registry,
        )
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("packet.transform", [source])
        self.assertEqual(caught.exception.code, "E3009")

    def test_record_inputs_are_budgeted_before_any_marshalling(self):
        schema = self.make_record_schema(limit=700_000)
        registry = RecordSchemaRegistry((schema,))
        signature = NativeRecordType(41, 1)
        record = decode_record(schema, encode_record(schema, (b"x" * 600_000, 1)))
        class CountingAdapter:
            def __init__(self):
                self.called = False
            def invoke(self, _function_id, _arguments):
                self.called = True
                return None
        adapter = CountingAdapter()
        bridge = NativeBridge(
            adapter,
            {"packet.combine": {
                "arguments": (signature, signature),
                "result": "void",
                "capability": "native.records",
            }},
            ("native.records",),
            registry,
        )
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("packet.combine", [record, record])
        self.assertEqual(caught.exception.code, "E3009")
        self.assertFalse(adapter.called)

    def test_mixed_record_and_bytes_inputs_share_preflight_budget(self):
        schema = self.make_record_schema(limit=700_000)
        registry = RecordSchemaRegistry((schema,))
        signature = NativeRecordType(41, 1)
        record = decode_record(schema, encode_record(schema, (b"r" * 600_000, 1)))

        class CountingAdapter:
            def __init__(self):
                self.called = False

            def invoke(self, _function_id, _arguments):
                self.called = True
                return None

        adapter = CountingAdapter()
        bridge = NativeBridge(
            adapter,
            {"packet.combine": {
                "arguments": (signature, "bytes"),
                "result": "void",
                "capability": "native.records",
            }},
            ("native.records",),
            registry,
        )
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("packet.combine", [record, NativeBuffer(b"b" * 500_000)])
        self.assertEqual(caught.exception.code, "E3009")
        self.assertFalse(adapter.called)

    def test_record_input_and_bytes_output_share_aggregate_budget(self):
        schema = self.make_record_schema(limit=700_000)
        registry = RecordSchemaRegistry((schema,))
        signature = NativeRecordType(41, 1)
        record = decode_record(schema, encode_record(schema, (b"r" * 600_000, 1)))

        class BytesOutputAdapter:
            def invoke(self, _function_id, _arguments):
                return NativeBuffer(b"o" * 500_000)

        bridge = NativeBridge(
            BytesOutputAdapter(),
            {"packet.transform": {
                "arguments": (signature,),
                "result": "bytes",
                "capability": "native.records",
            }},
            ("native.records",),
            registry,
        )
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("packet.transform", [record])
        self.assertEqual(caught.exception.code, "E3009")

    def test_bytes_input_and_record_output_share_aggregate_budget(self):
        schema = self.make_record_schema(limit=700_000)
        registry = RecordSchemaRegistry((schema,))
        signature = NativeRecordType(41, 1)

        class RecordOutputAdapter:
            def invoke(self, _function_id, _arguments):
                return encode_record(schema, (b"o" * 500_000, 2))

        bridge = NativeBridge(
            RecordOutputAdapter(),
            {"packet.transform": {
                "arguments": ("bytes",),
                "result": signature,
                "capability": "native.records",
            }},
            ("native.records",),
            registry,
        )
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("packet.transform", [NativeBuffer(b"i" * 600_000)])
        self.assertEqual(caught.exception.code, "E3009")

    def test_native_buffer_copies_non_contiguous_memoryview(self):
        source = bytearray(b"abcdefgh")
        view = memoryview(source)[::2]
        buffer = NativeBuffer(view)
        source[0] = ord("z")
        self.assertEqual(buffer.data, b"aceg")
        self.assertEqual(buffer.size, 4)

    def test_adapter_failure_releases_call_slot_and_close_completes(self):
        bridge, _ = self.make_bridge(adapter=BrokenNativeAdapter())
        with self.assertRaises(NativeBridgeError) as caught:
            bridge.call("math.add_i32", [1, 2])
        self.assertEqual(caught.exception.code, "E3005")
        bridge.close()
        self.assertTrue(bridge.closed)

    def test_record_schema_registry_rejects_invalid_entries(self):
        with self.assertRaises(TypeError):
            RecordSchemaRegistry((object(),))
        with self.assertRaises(ValueError):
            NativeRecordType(0, 1)
        with self.assertRaises(ValueError):
            NativeRecordType(41, 0)


if __name__ == "__main__":
    unittest.main()
