import ctypes
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from thangix.native_bridge import NativeBridge, NativeBuffer


_FIXTURE_DIR = Path(__file__).parent


class ReverseBytesAdapter:
    """Trusted test adapter: copies owned bytes across a fixed pointer/length ABI."""

    def __init__(self, library, symbol):
        function = getattr(library, symbol)
        byte_pointer = ctypes.POINTER(ctypes.c_uint8)
        function.argtypes = (byte_pointer, ctypes.c_size_t, byte_pointer, ctypes.c_size_t)
        function.restype = ctypes.c_size_t
        self._function = function

    def invoke(self, _function_id, arguments):
        source = arguments[0].data
        capacity = len(source)
        input_storage = (ctypes.c_uint8 * max(1, capacity))()
        if source:
            ctypes.memmove(input_storage, source, capacity)
        output_storage = (ctypes.c_uint8 * max(1, capacity))()
        written = self._function(input_storage, capacity, output_storage, capacity)
        if written > capacity:
            raise ValueError("native fixture returned an invalid output length")
        return NativeBuffer(bytes(output_storage[:written]))


def _make_bridge(library, symbol):
    adapter = ReverseBytesAdapter(library, symbol)
    functions = {
        "fixture.reverse_bytes": {
            "arguments": ("bytes",),
            "result": "bytes",
            "capability": "native.fixture.bytes",
        }
    }
    return NativeBridge(adapter, functions, ("native.fixture.bytes",))


class NativeBridgeCBytesFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not sys.platform.startswith("linux") or not shutil.which("cc"):
            raise unittest.SkipTest("C byte fixture requires Linux and cc")
        cls._temporary_directory = tempfile.TemporaryDirectory(prefix="thangix-c-bytes-")
        library_path = Path(cls._temporary_directory.name) / "libthangix_bytes.so"
        completed = subprocess.run(
            [
                shutil.which("cc"), "-std=c99", "-Wall", "-Wextra", "-Werror",
                "-shared", "-fPIC", str(_FIXTURE_DIR / "native_fixture.c"),
                "-o", str(library_path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if completed.returncode:
            cls._temporary_directory.cleanup()
            raise RuntimeError("C byte fixture compilation failed: " + completed.stderr[-2000:])
        cls.library = ctypes.CDLL(str(library_path))
        cls.bridge = _make_bridge(cls.library, "thangix_fixture_reverse_bytes")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_temporary_directory"):
            cls._temporary_directory.cleanup()

    def test_c_round_trip_preserves_binary_bytes_and_embedded_nuls(self):
        source = bytes((0, 255, 1, 0, 128, 42))
        result = self.bridge.call("fixture.reverse_bytes", [NativeBuffer(source)])
        self.assertEqual(result.data, source[::-1])

    def test_c_round_trip_handles_empty_buffer(self):
        result = self.bridge.call("fixture.reverse_bytes", [NativeBuffer(b"")])
        self.assertEqual(result.data, b"")

    def test_c_round_trip_at_exact_aggregate_call_limit(self):
        source = bytes(range(256)) * 2048
        result = self.bridge.call("fixture.reverse_bytes", [NativeBuffer(source)])
        self.assertEqual(len(result.data), 524288)
        self.assertEqual(result.data, source[::-1])


class NativeBridgeRustBytesFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rustc = shutil.which("rustc")
        if not sys.platform.startswith("linux") or not rustc:
            raise unittest.SkipTest("Rust byte fixture requires Linux and rustc")
        cls._temporary_directory = tempfile.TemporaryDirectory(prefix="thangix-rust-bytes-")
        library_path = Path(cls._temporary_directory.name) / "libthangix_rust_bytes.so"
        completed = subprocess.run(
            [
                rustc, "--edition=2021", "--crate-type", "cdylib",
                str(_FIXTURE_DIR / "native_fixture.rs"), "-o", str(library_path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if completed.returncode:
            cls._temporary_directory.cleanup()
            raise RuntimeError("Rust byte fixture compilation failed: " + completed.stderr[-2000:])
        cls.library = ctypes.CDLL(str(library_path))
        cls.bridge = _make_bridge(cls.library, "thangix_rust_reverse_bytes")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_temporary_directory"):
            cls._temporary_directory.cleanup()

    def test_rust_round_trip_preserves_binary_bytes_and_embedded_nuls(self):
        source = bytes((0, 255, 1, 0, 128, 42))
        result = self.bridge.call("fixture.reverse_bytes", [NativeBuffer(source)])
        self.assertEqual(result.data, source[::-1])

    def test_rust_round_trip_handles_empty_buffer(self):
        result = self.bridge.call("fixture.reverse_bytes", [NativeBuffer(b"")])
        self.assertEqual(result.data, b"")

    def test_rust_round_trip_at_exact_aggregate_call_limit(self):
        source = bytes(range(256)) * 2048
        result = self.bridge.call("fixture.reverse_bytes", [NativeBuffer(source)])
        self.assertEqual(len(result.data), 524288)
        self.assertEqual(result.data, source[::-1])


if __name__ == "__main__":
    unittest.main()
