import ctypes
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from thangix.native_bridge import NativeBridge, NativeBridgeError, NativeBuffer
from thangix.native_records import RecordField, RecordSchema, encode_record


_FIXTURE_DIR = Path(__file__).parent
_SCHEMA = RecordSchema(
    0x1234,
    2,
    "fixture.packet",
    (
        RecordField("count", "i32"),
        RecordField("active", "bool"),
        RecordField("label", "string", 16),
    ),
)
_GOLDEN = bytes.fromhex(
    "544858520100000034120000020003000e000000"
    "d6ffffff010500000068656c6c6f"
)


class ThxrFixtureAdapter:
    """Trusted test-only adapter for one fixed C ABI function."""

    def __init__(self, library):
        function = library.thangix_thxr_validate_echo
        byte_pointer = ctypes.POINTER(ctypes.c_uint8)
        function.argtypes = (
            byte_pointer, ctypes.c_size_t, byte_pointer, ctypes.c_size_t
        )
        function.restype = ctypes.c_size_t
        self._function = function

    def invoke(self, _function_id, arguments):
        source = arguments[0].data
        capacity = len(source)
        input_storage = (ctypes.c_uint8 * max(1, capacity))()
        if source:
            ctypes.memmove(input_storage, source, capacity)
        output_storage = (ctypes.c_uint8 * max(1, capacity))()
        written = self._function(
            input_storage, capacity, output_storage, capacity
        )
        if written != capacity:
            raise ValueError("native THXR fixture rejected the record")
        return NativeBuffer(bytes(output_storage[:written]))


def _make_bridge(library):
    adapter = ThxrFixtureAdapter(library)
    functions = {
        "fixture.validate_thxr": {
            "arguments": ("bytes",),
            "result": "bytes",
            "capability": "native.fixture.thxr",
        }
    }
    return NativeBridge(adapter, functions, ("native.fixture.thxr",))


def _compile_fixture(source_name, compiler_args, library_name, skip_message):
    compiler = shutil.which(compiler_args[0])
    if not sys.platform.startswith("linux") or not compiler:
        raise unittest.SkipTest(skip_message)
    temporary = tempfile.TemporaryDirectory(prefix="thangix-thxr-fixture-")
    library_path = Path(temporary.name) / library_name
    source_path = _FIXTURE_DIR / source_name
    command = [compiler, *compiler_args[1:], str(source_path), "-o", str(library_path)]
    completed = subprocess.run(
        command, capture_output=True, text=True, timeout=60, check=False
    )
    if completed.returncode:
        temporary.cleanup()
        raise RuntimeError(
            "THXR fixture compilation failed: " + completed.stderr[-2000:]
        )
    return temporary, ctypes.CDLL(str(library_path))


class _ThxrFixtureTests:
    @classmethod
    def setUpClass(cls):
        cls._temporary, library = _compile_fixture(
            cls.source_name,
            cls.compiler_args,
            cls.library_name,
            cls.skip_message,
        )
        cls.bridge = _make_bridge(library)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_temporary"):
            cls._temporary.cleanup()

    def test_python_encoder_matches_fixed_thxr_golden_bytes(self):
        encoded = encode_record(_SCHEMA, (-42, True, "hello"))
        self.assertEqual(encoded.data, _GOLDEN)

    def test_native_fixture_accepts_and_echoes_python_record(self):
        encoded = encode_record(_SCHEMA, (-42, True, "hello"))
        result = self.bridge.call("fixture.validate_thxr", [encoded])
        self.assertEqual(result.data, _GOLDEN)

    def test_native_fixture_rejects_malformed_boolean_and_header(self):
        malformed_boolean = bytearray(_GOLDEN)
        malformed_boolean[24] = 2
        malformed_header = bytearray(_GOLDEN)
        malformed_header[0] = 0
        for malformed in (malformed_boolean, malformed_header):
            with self.subTest(malformed=bytes(malformed).hex()):
                with self.assertRaises(NativeBridgeError) as caught:
                    self.bridge.call(
                        "fixture.validate_thxr", [NativeBuffer(malformed)]
                    )
                self.assertEqual(caught.exception.code, "E3005")


class NativeBridgeCThxrFixtureTests(_ThxrFixtureTests, unittest.TestCase):
    source_name = "native_record_fixture.c"
    compiler_args = ("cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                     "-shared", "-fPIC")
    library_name = "libthangix_thxr_c.so"
    skip_message = "C THXR fixture requires Linux and cc"


class NativeBridgeRustThxrFixtureTests(_ThxrFixtureTests, unittest.TestCase):
    source_name = "native_record_fixture.rs"
    compiler_args = ("rustc", "--edition=2021", "--crate-type", "cdylib")
    library_name = "libthangix_thxr_rust.so"
    skip_message = "Rust THXR fixture requires Linux and rustc"


if __name__ == "__main__":
    unittest.main()
