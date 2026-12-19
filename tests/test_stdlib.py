import tempfile
import unittest
from pathlib import Path

from thangix.cli import run_source
from thangix.parser import ParseError
from thangix.runtime import RuntimeErrorThangix


class StandardLibraryTests(unittest.TestCase):
    def execute(self, source, input_fn=input, file_root=None):
        output = []
        run_source(source, output.append, input_fn=input_fn, file_root=file_root)
        return output

    def test_math_module(self):
        self.assertEqual(self.execute("import math\nprint(math.sqrt(81))\nprint(math.pi > 3.0)"), ["9.0", "true"])


    def test_math_domain_errors_are_normalized(self):
        cases = (
            "import math\nmath.sqrt(-1)",
            "import math\nmath.pow(0, -1)",
        )
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaisesRegex(
                    RuntimeErrorThangix,
                    "invalid operation for the supplied arguments",
                ):
                    self.execute(source)

    def test_string_module(self):
        self.assertEqual(
            self.execute('import string\nprint(string.upper("Thangix"))\nprint(string.split("a,b", ","))\nprint(string.join("-", ["a", "b"]))'),
            ["THANGIX", "[a, b]", "a-b"],
        )

    def test_list_module_mutates_array(self):
        self.assertEqual(
            self.execute("import list\nlet values = [3, 1]\nlist.push(values, 2)\nlist.sort(values)\nprint(values)\nprint(list.pop(values))"),
            ["[1, 2, 3]", "3"],
        )

    def test_random_module(self):
        self.assertEqual(self.execute("import random\nprint(random.randint(4, 4))"), ["4"])

    def test_json_module(self):
        self.assertEqual(
            self.execute('import json\nprint(json.stringify([1, "ok", true]))\nprint(json.parse("[1,2]"))'),
            ['[1,"ok",true]', "[1, 2]"],
        )

    def test_json_rejects_excessive_nesting(self):
        nested = "[" * 10000 + "0" + "]" * 10000
        source = 'import json\njson.parse("' + nested + '")'
        with self.assertRaisesRegex(RuntimeErrorThangix, "invalid JSON"):
            self.execute(source)

    def test_json_rejects_circular_values_cleanly(self):
        source = "import json\nlet values = []\npush(values, values)\njson.stringify(values)"
        with self.assertRaisesRegex(RuntimeErrorThangix, "unsupported value"):
            self.execute(source)

    def test_time_module(self):
        self.assertEqual(self.execute("import time\nprint(time.unix() > 0)\nprint(time.unix_ms() > 0)\nprint(time.iso() != null)"), ["true", "true", "true"])

    def test_collections_module(self):
        self.assertEqual(
            self.execute("import collections\nprint(collections.unique([1, 2, 1, 3]))\nprint(collections.count([1, 2, 1], 1))"),
            ["[1, 2, 3]", "2"],
        )

    def test_system_module_constants(self):
        self.assertEqual(self.execute('import system\nprint(system.name != "")\nprint(system.version != "")'), ["true", "true"])

    def test_unknown_module(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Unknown standard module"):
            self.execute("import unknown")

    def test_import_rejects_quoted_file_path(self):
        with self.assertRaisesRegex(ParseError, "file paths and external modules are not allowed"):
            self.execute('import "../outside.thx"')

    def test_import_rejects_absolute_path(self):
        with self.assertRaisesRegex(ParseError, "file paths and external modules are not allowed"):
            self.execute('import "/tmp/outside.thx"')

    def test_import_rejects_url(self):
        with self.assertRaisesRegex(ParseError, "file paths and external modules are not allowed"):
            self.execute('import "https://example.com/module.thx"')

    def test_unknown_member(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "has no member"):
            self.execute("import math\nprint(math.not_real)")

    def test_invalid_json_has_language_error(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "invalid JSON"):
            self.execute('import json\njson.parse("{")')

    def test_math_round_requires_integer_digits(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "digits must be an integer"):
            self.execute("import math\nmath.round(2.5, 1.5)")

    def test_string_split_rejects_empty_separator(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "separator cannot be empty"):
            self.execute('import string\nstring.split("abc", "")')

    def test_string_replace_rejects_oversized_result(self):
        source = 'import string\nstring.replace("' + ("a" * 500001) + '", "a", "' + ("b" * 2) + '")'
        with self.assertRaisesRegex(RuntimeErrorThangix, "1000000 character limit"):
            self.execute(source)

    def test_string_split_rejects_oversized_array(self):
        source = 'import string\nstring.split("' + (",".join(["x"] * 100002)) + '", ",")'
        with self.assertRaisesRegex(RuntimeErrorThangix, "100000 item limit"):
            self.execute(source)

    def test_list_push_rejects_oversized_array(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "100000 item limit"):
            self.execute("import list\nlist.push(range(100000), 1)")

    def test_json_rejects_non_standard_constants(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "invalid JSON"):
            self.execute('import json\njson.parse("NaN")')

    def test_io_read_line_and_number(self):
        inputs = iter(["Thangix", "42"])
        output = self.execute(
            'import io\nprint(io.read_line("Name:"))\nprint(io.read_number("Age:"))',
            input_fn=lambda prompt: next(inputs),
        )
        self.assertEqual(output, ["Thangix", "42"])

    def test_io_read_number_rejects_non_finite_values(self):
        for value in ("nan", "inf", "-inf", "1e9999"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(RuntimeErrorThangix, "number must be finite"):
                    self.execute(
                        'import io\nio.read_number()',
                        input_fn=lambda prompt, value=value: value,
                    )

    def test_collections_unique_preserves_order_and_mixed_values(self):
        self.assertEqual(
            self.execute('import collections\nprint(collections.unique([1, "1", 2, 1, "1"]))'),
            ["[1, 1, 2]"],
        )

    def test_collections_unique_handles_unhashable_values(self):
        self.assertEqual(
            self.execute("import collections\nprint(collections.unique([[1], [1], [2]]))"),
            ["[[1], [2]]"],
        )

    def test_io_print(self):
        self.assertEqual(
            self.execute('import io\nio.print("hello", 42, true)'),
            ["hello 42 true"],
        )

    def test_file_read_write_append_and_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            output = self.execute(
                'import file\nfile.write_text("notes.txt", "A")\nfile.append_text("notes.txt", "B")\nprint(file.exists("notes.txt"))\nprint(file.read_text("notes.txt"))',
                file_root=directory,
            )
            self.assertEqual(output, ["true", "AB"])
            self.assertEqual(
                (Path(directory) / ".thangix_data" / "notes.txt").read_text(),
                "AB",
            )

    def test_file_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.write_text("../outside.txt", "no")', file_root=directory)

    def test_file_rejects_absolute_path(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.exists("/tmp/outside.txt")', file_root=directory)

    def test_file_rejects_symlink_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / "outside.txt"
            outside.write_text("protected", encoding="utf-8")
            data = root / ".thangix_data"
            data.mkdir()
            link = data / "escape.txt"
            try:
                link.symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("symbolic links are unavailable on this platform")
            with self.assertRaisesRegex(RuntimeErrorThangix, "symbolic links"):
                self.execute('import file\nfile.read_text("escape.txt")', file_root=directory)

    def test_file_rejects_symlinked_data_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / "outside"
            outside.mkdir()
            try:
                (root / ".thangix_data").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symbolic links are unavailable on this platform")
            with self.assertRaisesRegex(RuntimeErrorThangix, "symbolic link"):
                self.execute('import file\nfile.exists("notes.txt")', file_root=directory)

    def test_file_read_enforces_size_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / ".thangix_data"
            data.mkdir()
            (data / "large.txt").write_bytes(b"x" * 1_000_001)
            with self.assertRaisesRegex(RuntimeErrorThangix, "exceeds 1 MB limit"):
                self.execute('import file\nfile.read_text("large.txt")', file_root=directory)

    def test_file_read_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "file does not exist"):
                self.execute('import file\nfile.read_text("missing.txt")', file_root=directory)


    def test_standard_library_errors_have_stable_codes_hints_and_locations(self):
        cases = (
            ('import math\nmath.sqrt(-1)', "E3004"),
            ('import string\nstring.upper(1)', "E3003"),
            ('import math\nmath.sqrt()', "E3002"),
            ('import math\nmath.unknown()', "E3001"),
            ('import math\nprint(math.unknown_member)', "E3001"),
            ('import json\njson.parse("{")', "E3006"),
            ('import random\nrandom.randint(5, 1)', "E3004"),
            ('import list\nlist.pop([])', "E3004"),
            ('import file\nfile.read_text("../outside.txt")', "E3007"),
            ('import file\nfile.read_text("missing.txt")', "E3008"),
        )
        for source, expected_code in cases:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    self.execute(source, file_root=directory)
                error = caught.exception
                self.assertEqual(error.code, expected_code)
                self.assertTrue(error.hint)
                self.assertEqual((error.line, error.column), (2, 1))


    def test_unknown_standard_library_apis_have_stable_codes(self):
        modules = ("math", "string", "list", "random", "json", "time", "collections", "io", "file")
        for module in modules:
            with self.subTest(module=module), tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    self.execute(f"import {module}\n{module}.unknown_function()", file_root=directory)
                self.assertEqual(caught.exception.code, "E3001")
                self.assertTrue(caught.exception.hint)
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import system\nsystem.unknown_member")
        self.assertEqual(caught.exception.code, "E3001")

    def test_io_input_failure_has_stable_diagnostic(self):
        def unavailable(_prompt):
            raise EOFError
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import io\nio.read_line()', input_fn=unavailable)
        self.assertEqual(caught.exception.code, "E3005")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_io_output_failure_has_stable_diagnostic(self):
        def unavailable(_value):
            raise OSError
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source('import io\nio.print("hello")', output=unavailable)
        self.assertEqual(caught.exception.code, "E3005")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_io_non_finite_number_has_stable_diagnostic(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import io\nio.read_number()', input_fn=lambda prompt: "nan")
        self.assertEqual(caught.exception.code, "E3004")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_stdlib_collection_growth_limit_has_stable_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import list\nlist.push(range(100000), 1)")
        self.assertEqual(caught.exception.code, "E3009")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_file_size_limit_has_dedicated_code(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / ".thangix_data"
            data.mkdir()
            (data / "large.txt").write_bytes(b"x" * 1_000_001)
            with self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute('import file\nfile.read_text("large.txt")', file_root=directory)
        self.assertEqual(caught.exception.code, "E3009")
        self.assertTrue(caught.exception.hint)


    def test_device_module_exposes_hardware_snapshot(self):
        output = self.execute(
            "import device\n"
            "print(device.os_name != \"\")\n"
            "print(device.architecture != \"\")\n"
            "print(device.cpu_cores > 0)\n"
            "print(device.ram_total_bytes == null or device.ram_total_bytes > 0)\n"
            "print(device.storage_total_bytes == null or device.storage_total_bytes > 0)"
        )
        self.assertEqual(output, ["true", "true", "true", "true", "true"])

    def test_device_module_unknown_members_are_rejected(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "has no member"):
            self.execute("import device\nprint(device.not_a_real_property)")

    def test_device_detection_identifies_android_without_shell_commands(self):
        from thangix.device import _device_type
        self.assertEqual(_device_type(True), "android_phone_or_tablet")

    def test_android_memory_uses_proc_meminfo(self):
        from unittest.mock import patch
        from thangix.device import _memory
        meminfo = "MemTotal: 3841420 kB\nMemAvailable: 812900 kB\n"
        with patch("thangix.device.platform.system", return_value="Android"), patch(
            "thangix.device._read", return_value=meminfo
        ):
            total, available = _memory()
        self.assertEqual(total, 3841420 * 1024)
        self.assertEqual(available, 812900 * 1024)

    def test_android_arm_cpu_part_is_decoded(self):
        from unittest.mock import patch
        from thangix.device import _cpu_name
        cpuinfo = (
            "processor : 0\nCPU implementer : 0x41\nCPU part : 0xd05\n"
            "processor : 1\nCPU implementer : 0x41\nCPU part : 0xd05\n"
        )
        with patch("thangix.device.platform.system", return_value="Android"), patch(
            "thangix.device._read", return_value=cpuinfo
        ):
            self.assertEqual(_cpu_name(), "ARM Cortex-A55")

    def test_android_cpu_part_without_implementer_does_not_crash(self):
        from unittest.mock import patch
        from thangix.device import _cpu_name
        with patch("thangix.device.platform.system", return_value="Android"), patch(
            "thangix.device._read", return_value="processor : 0\nCPU part : 0xd05\n"
        ), patch("thangix.device.platform.processor", return_value=""), patch(
            "thangix.device.platform.machine", return_value="aarch64"
        ):
            self.assertEqual(_cpu_name(), "aarch64")

    def test_android_cpu_implementer_does_not_leak_between_cores(self):
        from unittest.mock import patch
        from thangix.device import _cpu_name
        cpuinfo = (
            "processor : 0\nCPU implementer : 0x41\nCPU part : 0xd05\n"
            "processor : 1\nCPU part : 0xd0a\n"
        )
        with patch("thangix.device.platform.system", return_value="Android"), patch(
            "thangix.device._read", return_value=cpuinfo
        ):
            self.assertEqual(_cpu_name(), "ARM Cortex-A55")

    def test_android_heterogeneous_arm_cores_are_all_reported(self):
        from unittest.mock import patch
        from thangix.device import _cpu_name
        cpuinfo = (
            "processor : 0\nCPU implementer : 0x41\nCPU part : 0xd05\n"
            "processor : 1\nCPU implementer : 0x41\nCPU part : 0xd0a\n"
        )
        with patch("thangix.device.platform.system", return_value="Android"), patch(
            "thangix.device._read", return_value=cpuinfo
        ):
            self.assertEqual(_cpu_name(), "ARM Cortex-A55 + Cortex-A75")

    def test_android_gpu_egl_property_is_reported_as_family_only(self):
        from unittest.mock import patch
        from thangix.device import _gpu_name
        # Isolate Android's EGL fallback from host GPU devices (e.g. CI Hyper-V DRM).
        with patch("thangix.device._read", return_value=""), patch(
            "thangix.device.Path.glob", return_value=[]
        ):
            self.assertEqual(
                _gpu_name({"ro.hardware.egl": "mali"}),
                "Mali GPU (exact model unavailable)",
            )

    def test_linux_device_detection_tolerates_power_supply_permission_error(self):
        from unittest.mock import patch
        from thangix.device import _device_type

        with patch("thangix.device.platform.system", return_value="Linux"), patch(
            "thangix.device._read", return_value=""
        ), patch(
            "thangix.device.Path.glob", side_effect=PermissionError("permission denied")
        ):
            self.assertEqual(_device_type(False), "linux_pc_unknown_form_factor")

    def test_windows_unknown_battery_status_keeps_form_factor_unknown(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from thangix.device import _device_type

        def get_power_status(pointer):
            pointer._obj.BatteryFlag = 0
            return 1

        kernel32 = SimpleNamespace(GetSystemPowerStatus=get_power_status)
        with patch("thangix.device.platform.system", return_value="Windows"), patch(
            "thangix.device.ctypes.windll",
            SimpleNamespace(kernel32=kernel32),
            create=True,
        ):
            self.assertEqual(_device_type(False), "windows_pc_unknown_form_factor")

    def test_device_detection_identifies_macbook(self):
        from unittest.mock import patch
        from thangix.device import _device_type
        with patch("thangix.device.platform.system", return_value="Darwin"), patch(
            "thangix.device._model", return_value="MacBookPro18,3"
        ):
            self.assertEqual(_device_type(False), "laptop")

    def test_device_snapshot_has_stable_schema(self):
        from thangix.device import collect_device_info
        info = collect_device_info()
        required = {
            "type", "model", "manufacturer", "os_name", "os_version",
            "architecture", "cpu_name", "cpu_cores", "ram_total_bytes",
            "ram_available_bytes", "ram_used_bytes", "gpu_name",
            "storage_total_bytes", "storage_free_bytes",
        }
        self.assertTrue(required.issubset(info))
        self.assertIsInstance(info["cpu_cores"], int)
        self.assertGreater(info["cpu_cores"], 0)
        self.assertIsInstance(info["os_name"], str)
        self.assertIsInstance(info["gpu_name"], str)

    def test_wrong_module_argument_type(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "requires a string"):
            self.execute("import string\nstring.upper(42)")


if __name__ == "__main__":
    unittest.main()
