"""Read-only, dependency-free host hardware discovery for Thangix."""
import ctypes
import os
import platform
import shutil
import sys
from pathlib import Path


_UNKNOWN = "unknown"
_GIB = 1024 ** 3


def _read(path, limit=1_000_000):
    try:
        with open(path, "rb") as stream:
            data = stream.read(limit)
        return data.decode("utf-8", errors="replace").replace("\x00", "").strip()
    except (OSError, ValueError):
        return ""


def _properties(paths):
    result = {}
    for path in paths:
        for line in _read(path).splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                result.setdefault(key.strip(), value.strip())
    return result


def _is_android():
    return (
        platform.system() == "Android"
        or bool(os.environ.get("ANDROID_ROOT") or os.environ.get("ANDROID_DATA"))
    )


def _android_properties():
    """Read public Android system properties through bionic libc, without getprop."""
    keys = (
        "ro.product.model",
        "ro.product.device",
        "ro.product.manufacturer",
        "ro.product.brand",
        "ro.soc.model",
        "ro.hardware",
        "ro.board.platform",
        "ro.hardware.egl",
        "ro.hardware.vulkan",
        "ro.build.version.release",
        "ro.build.version.sdk",
    )
    result = _properties(("/system/build.prop", "/system/system/build.prop"))
    try:
        libc = ctypes.CDLL("libc.so")
        get_property = libc.__system_property_get
        get_property.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        get_property.restype = ctypes.c_int
        for key in keys:
            value = ctypes.create_string_buffer(256)
            if get_property(key.encode("ascii"), value) > 0:
                result[key] = value.value.decode("utf-8", errors="replace").strip()
    except (AttributeError, OSError):
        pass
    return result


def _mac_sysctl(name):
    try:
        library = ctypes.CDLL(None)
        query = library.sysctlbyname
        query.argtypes = [
            ctypes.c_char_p, ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t,
        ]
        query.restype = ctypes.c_int
        size = ctypes.c_size_t(0)
        encoded = name.encode("ascii")
        if query(encoded, None, ctypes.byref(size), None, 0) != 0 or not size.value:
            return ""
        buffer = ctypes.create_string_buffer(size.value)
        if query(encoded, buffer, ctypes.byref(size), None, 0) != 0:
            return ""
        raw = buffer.raw[:size.value].rstrip(b"\x00")
        if name == "hw.memsize":
            return str(int.from_bytes(raw, byteorder=sys.byteorder))
        return raw.decode("utf-8", errors="replace").strip()
    except (AttributeError, OSError, ValueError):
        return ""


def _cpu_name():
    if platform.system() == "Darwin":
        value = _mac_sysctl("machdep.cpu.brand_string")
        if value:
            return value
    info = _read("/proc/cpuinfo")
    preferred = ("model name", "hardware", "processor", "model")
    values = {}
    arm_parts = set()
    arm_implementer = ""
    for line in info.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if not value:
            continue
        if key == "processor" and value.isdigit():
            arm_implementer = ""
            continue
        if key in preferred:
            values.setdefault(key, value)
        elif key == "cpu implementer":
            arm_implementer = value.lower()
        elif key == "cpu part" and arm_implementer:
            arm_parts.add((arm_implementer, value.lower()))

    if arm_parts:
        arm_cores = {
            ("0x41", "0xd03"): "Cortex-A53",
            ("0x41", "0xd04"): "Cortex-A35",
            ("0x41", "0xd05"): "Cortex-A55",
            ("0x41", "0xd07"): "Cortex-A57",
            ("0x41", "0xd08"): "Cortex-A72",
            ("0x41", "0xd09"): "Cortex-A73",
            ("0x41", "0xd0a"): "Cortex-A75",
            ("0x41", "0xd0b"): "Cortex-A76",
            ("0x41", "0xd0c"): "Neoverse-N1",
            ("0x41", "0xd0d"): "Cortex-A77",
            ("0x41", "0xd40"): "Neoverse-V1",
            ("0x41", "0xd41"): "Cortex-A78",
            ("0x41", "0xd44"): "Cortex-X1",
            ("0x41", "0xd46"): "Cortex-A510",
            ("0x41", "0xd47"): "Cortex-A710",
            ("0x41", "0xd48"): "Cortex-X2",
            ("0x41", "0xd4d"): "Cortex-A715",
        }
        detected = sorted({
            arm_cores[part] for part in arm_parts if part in arm_cores
        })
        if detected:
            return "ARM " + " + ".join(detected)
    for key in preferred:
        if values.get(key):
            return values[key]
    return platform.processor() or platform.machine() or _UNKNOWN


def _model(android, properties):
    if platform.system() == "Darwin":
        value = _mac_sysctl("hw.model")
        if value:
            return value
    if android:
        value = properties.get("ro.product.model") or properties.get("ro.product.device")
        if value:
            return value
        value = _read("/proc/device-tree/model")
        if value:
            return value
    for path in (
        "/sys/class/dmi/id/product_name",
        "/sys/firmware/devicetree/base/model",
        "/proc/device-tree/model",
    ):
        value = _read(path)
        if value:
            return value
    return _UNKNOWN


def _manufacturer(android, properties):
    if platform.system() == "Darwin":
        return "Apple"
    if android:
        value = properties.get("ro.product.manufacturer") or properties.get("ro.product.brand")
        if value:
            return value
    for path in ("/sys/class/dmi/id/sys_vendor", "/sys/class/dmi/id/board_vendor"):
        value = _read(path)
        if value:
            return value
    return _UNKNOWN


def _memory():
    if platform.system() == "Darwin":
        total = _mac_sysctl("hw.memsize")
        return (int(total), None) if total.isdigit() else (None, None)

    if platform.system() == "Windows":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(status)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                total = int(status.ullTotalPhys)
                available = int(status.ullAvailPhys)
                return total, available
        except (AttributeError, OSError):
            pass
        return None, None

    if platform.system() in ("Linux", "Android"):
        values = {}
        for line in _read("/proc/meminfo").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                values[parts[0].rstrip(":")] = int(parts[1]) * 1024
        total = values.get("MemTotal")
        available = values.get("MemAvailable")
        if total is not None:
            if available is None:
                available = sum(values.get(key, 0) for key in ("MemFree", "Buffers", "Cached"))
            return total, min(total, available)
    return None, None


def _gpu_name(properties=None):
    for path in (
        "/sys/class/kgsl/kgsl-3d0/gpu_model",
        "/sys/class/misc/mali0/device/gpuinfo",
        "/sys/devices/platform/gpu/gpu_model",
    ):
        value = _read(path, 4096)
        if value:
            return value.splitlines()[0][:256]

    drm = Path("/sys/class/drm")
    try:
        for card in sorted(drm.glob("card[0-9]*")):
            uevent = _read(card / "device/uevent", 4096)
            fields = dict(
                line.split("=", 1) for line in uevent.splitlines() if "=" in line
            )
            driver = fields.get("DRIVER")
            vendor = _read(card / "device/vendor", 64)
            device = _read(card / "device/device", 64)
            if driver:
                suffix = " ".join(part for part in (vendor, device) if part)
                return (driver + (" (" + suffix + ")" if suffix else ""))[:256]
    except OSError:
        pass

    # Android's EGL property identifies the graphics stack, not the exact GPU SKU.
    egl = (properties or {}).get("ro.hardware.egl", "").lower()
    if "mali" in egl:
        return "Mali GPU (exact model unavailable)"
    return _UNKNOWN


def _device_type(android):
    if android:
        return "android_phone_or_tablet"

    system = platform.system()
    if system == "Linux":
        chassis = _read("/sys/class/dmi/id/chassis_type", 32)
        if chassis.isdigit():
            kind = int(chassis)
            if kind in (8, 9, 10, 14, 30, 31, 32):
                return "laptop_or_tablet"
            if kind in (3, 4, 5, 6, 7, 13, 15, 16):
                return "desktop"
        try:
            has_battery = any(Path("/sys/class/power_supply").glob("BAT*"))
        except OSError:
            has_battery = False
        if has_battery:
            return "laptop"
        return "linux_pc_unknown_form_factor"

    if system == "Windows":
        class PowerStatus(ctypes.Structure):
            _fields_ = [
                ("ACLineStatus", ctypes.c_ubyte),
                ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte),
                ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong),
                ("BatteryFullLifeTime", ctypes.c_ulong),
            ]
        status = PowerStatus()
        try:
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
                if status.BatteryFlag == 128:
                    return "desktop_or_batteryless_pc"
                if status.BatteryFlag in (0, 255):
                    return "windows_pc_unknown_form_factor"
                return "laptop_or_tablet"
        except (AttributeError, OSError):
            pass
        return "windows_pc_unknown_form_factor"

    if system == "Darwin":
        model = _model(False, {})
        if model.startswith("MacBook"):
            return "laptop"
        if model.startswith(("iMac", "Macmini", "MacPro", "MacStudio")):
            return "desktop"
        return "mac_unknown_form_factor"
    return _UNKNOWN


def collect_device_info():
    """Return a stable, read-only snapshot. Unavailable values are None or 'unknown'."""
    android = _is_android()
    system = platform.system()
    properties = _android_properties() if android else {}
    total_ram, available_ram = _memory()

    try:
        home = Path.home()
        storage_path = str(home)
        disk = shutil.disk_usage(storage_path)
        storage_total, storage_free = int(disk.total), int(disk.free)
    except (OSError, AttributeError, RuntimeError):
        storage_path = _UNKNOWN
        storage_total, storage_free = None, None

    os_name = "Android" if android else {
        "Linux": "Linux",
        "Windows": "Windows",
        "Darwin": "macOS",
    }.get(system, system or _UNKNOWN)

    if android:
        os_version = (
            properties.get("ro.build.version.release")
            or properties.get("ro.build.version.sdk")
            or _UNKNOWN
        )
    else:
        os_version = platform.mac_ver()[0] if system == "Darwin" else platform.release()
        os_version = os_version or _UNKNOWN

    return {
        "type": _device_type(android),
        "model": _model(android, properties),
        "manufacturer": _manufacturer(android, properties),
        "os_name": os_name,
        "os_version": os_version,
        "architecture": platform.machine() or _UNKNOWN,
        "cpu_name": _cpu_name(),
        "cpu_cores": os.cpu_count() or 0,
        "ram_total_bytes": total_ram,
        "ram_available_bytes": available_ram,
        "ram_used_bytes": (
            total_ram - available_ram
            if total_ram is not None and available_ram is not None
            else None
        ),
        "ram_total_gib": round(total_ram / _GIB, 2) if total_ram is not None else None,
        "ram_available_gib": round(available_ram / _GIB, 2) if available_ram is not None else None,
        "gpu_name": _gpu_name(properties),
        "storage_path": storage_path,
        "storage_total_bytes": storage_total,
        "storage_free_bytes": storage_free,
        "storage_used_bytes": (
            storage_total - storage_free
            if storage_total is not None and storage_free is not None
            else None
        ),
        "storage_total_gib": round(storage_total / _GIB, 2) if storage_total is not None else None,
        "storage_free_gib": round(storage_free / _GIB, 2) if storage_free is not None else None,
    }
