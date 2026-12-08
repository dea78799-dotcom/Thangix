import ctypes
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from thangix.cli import run_source
from thangix.native_bridge import NativeBridge


_FIXTURE_SOURCE = Path(__file__).with_name("native_fixture.c")


class CFixtureAdapter:
    """Test-only adapter bound to known symbols in the controlled fixture."""

    def __init__(self, library):
        add_i32 = library.thangix_fixture_add_i32
        add_i32.argtypes = (ctypes.c_int32, ctypes.c_int32)
        add_i32.restype = ctypes.c_int32

        scale_f64 = library.thangix_fixture_scale_f64
        scale_f64.argtypes = (ctypes.c_double, ctypes.c_double)
        scale_f64.restype = ctypes.c_double

        is_positive = library.thangix_fixture_is_positive
        is_positive.argtypes = (ctypes.c_int32,)
        is_positive.restype = ctypes.c_bool

        self._functions = {
            "fixture.add_i32": add_i32,
            "fixture.scale_f64": scale_f64,
            "fixture.is_positive": is_positive,
        }

    def invoke(self, function_id, arguments):
        function = self._functions[function_id]
        return function(*arguments)


@unittest.skipUnless(
    sys.platform.startswith("linux") and shutil.which("cc"),
    "C shared-library fixture requires Linux and a C compiler",
)
class NativeBridgeCFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._temporary_directory = tempfile.TemporaryDirectory(prefix="thangix-native-")
        library_path = Path(cls._temporary_directory.name) / "libthangix_fixture.so"
        command = [
            shutil.which("cc"),
            "-std=c99",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-shared",
            "-fPIC",
            str(_FIXTURE_SOURCE),
            "-o",
            str(library_path),
        ]
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if completed.returncode != 0:
            cls._temporary_directory.cleanup()
            raise RuntimeError(
                "Could not compile the controlled C fixture: " + completed.stderr[-2000:]
            )

        library = ctypes.CDLL(str(library_path))
        cls.library = library
        adapter = CFixtureAdapter(cls.library)
        functions = {
            "fixture.add_i32": {
                "arguments": ("i32", "i32"),
                "result": "i32",
                "capability": "native.fixture",
            },
            "fixture.scale_f64": {
                "arguments": ("f64", "f64"),
                "result": "f64",
                "capability": "native.fixture",
            },
            "fixture.is_positive": {
                "arguments": ("i32",),
                "result": "bool",
                "capability": "native.fixture",
            },
        }
        cls.bridge = NativeBridge(adapter, functions, ("native.fixture",))

    @classmethod
    def tearDownClass(cls):
        cls._temporary_directory.cleanup()

    def test_thangix_calls_compiled_c_functions_through_registered_adapter(self):
        output = []
        run_source(
            'import native\n'
            'print(native.call("fixture.add_i32", [20, 22]))\n'
            'print(native.call("fixture.scale_f64", [1.5, 2.0]))\n'
            'print(native.call("fixture.is_positive", [7]))',
            output=output.append,
            native_bridge=self.bridge,
        )
        self.assertEqual(output, ["42", "3.0", "true"])


if __name__ == "__main__":
    unittest.main()
