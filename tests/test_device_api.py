import unittest
from unittest.mock import patch

from thangix.cli import run_source
from thangix.runtime import RuntimeErrorThangix


class DeviceApiTests(unittest.TestCase):
    def test_device_module_rejects_member_assignment(self):
        with self.assertRaisesRegex(
            RuntimeErrorThangix,
            "Only struct instances have assignable properties",
        ):
            run_source(
                'import device\ndevice.os_name = "modified"',
                output=lambda _value: None,
            )

    def test_device_import_captures_a_stable_snapshot(self):
        snapshots = iter((
            {"os_name": "snapshot-one"},
            {"os_name": "snapshot-two"},
        ))
        output = []
        with patch(
            "thangix.stdlib.collect_device_info",
            side_effect=lambda: next(snapshots),
        ) as collect:
            run_source(
                "import device\n"
                "let original = device\n"
                "import device\n"
                "print(original.os_name)\n"
                "print(device.os_name)",
                output=output.append,
            )

        self.assertEqual(output, ["snapshot-one", "snapshot-two"])
        self.assertEqual(collect.call_count, 2)


if __name__ == "__main__":
    unittest.main()
