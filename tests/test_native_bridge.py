import threading
import time
import unittest

from thangix.cli import run_source
from thangix.native_bridge import MAX_NATIVE_BUFFER_BYTES, NativeBridge, NativeBridgeError, NativeBuffer
from thangix.runtime import RuntimeErrorThangix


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
        self.assertEqual(buffer.data, b"\\x01\\x02\\x03")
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


if __name__ == "__main__":
    unittest.main()
