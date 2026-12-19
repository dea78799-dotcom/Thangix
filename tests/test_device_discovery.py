import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

from thangix.device import collect_device_info


class DeviceDiscoveryTests(unittest.TestCase):
    def collect_android_snapshot(self, *, home_unavailable=False):
        with ExitStack() as stack:
            replacements = {
                "thangix.device._is_android": True,
                "thangix.device.platform.system": "Linux",
                "thangix.device._android_properties": {},
                "thangix.device._memory": (None, None),
                "thangix.device._device_type": "android_phone_or_tablet",
                "thangix.device._model": "test-model",
                "thangix.device._manufacturer": "test-vendor",
                "thangix.device._cpu_name": "test-cpu",
                "thangix.device._gpu_name": "unknown",
                "thangix.device.platform.release": "6.1.0-test-kernel",
                "thangix.device.platform.machine": "aarch64",
                "thangix.device.os.cpu_count": 8,
                "thangix.device.shutil.disk_usage": SimpleNamespace(
                    total=1024, free=512
                ),
            }
            for target, value in replacements.items():
                stack.enter_context(patch(target, return_value=value))
            if home_unavailable:
                stack.enter_context(
                    patch(
                        "thangix.device.Path.home",
                        side_effect=RuntimeError("home directory unavailable"),
                    )
                )
            return collect_device_info()

    def test_android_os_version_never_falls_back_to_kernel_release(self):
        info = self.collect_android_snapshot()
        self.assertEqual(info["os_version"], "unknown")

    def test_unavailable_home_directory_does_not_break_device_snapshot(self):
        info = self.collect_android_snapshot(home_unavailable=True)
        self.assertEqual(info["storage_path"], "unknown")
        self.assertIsNone(info["storage_total_bytes"])
        self.assertIsNone(info["storage_free_bytes"])


if __name__ == "__main__":
    unittest.main()
