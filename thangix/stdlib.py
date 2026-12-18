import datetime
import json
import math
import os
import platform
import shutil
import sys
from pathlib import Path, PureWindowsPath
import random
import socket
import time


MAX_COLLECTION_ITEMS = 100_000
MAX_STRING_LENGTH = 1_000_000


class StandardLibraryError(Exception):
    def __init__(self, message, *, code="E3099", hint="Review the standard-library operation and its arguments."):
        super().__init__(str(message))
        self.code = code
        self.hint = hint




def _arity(name, args, minimum, maximum=None):
    maximum = minimum if maximum is None else maximum
    if not minimum <= len(args) <= maximum:
        expected = str(minimum) if minimum == maximum else f"{minimum} to {maximum}"
        raise StandardLibraryError(
            f"{name}() expects {expected} argument(s), got {len(args)}",
            code="E3002",
            hint=f"Pass {expected} argument(s) to {name}().",
        )


def _number(name, value):
    if type(value) not in (int, float):
        raise StandardLibraryError(f"{name}() requires a number", code="E3003", hint="Pass an integer or floating-point number.")


def _string(name, value):
    if type(value) is not str:
        raise StandardLibraryError(f"{name}() requires a string", code="E3003", hint="Pass a string value.")


def _array(name, value):
    if type(value) is not list:
        raise StandardLibraryError(f"{name}() requires an array", code="E3003", hint="Pass an array value.")


def _math(name, args):
    if name in ("pi", "e"):
        if args:
            raise StandardLibraryError(f"math.{name} is a constant", code="E3001", hint="Read this constant without calling it.")
        return getattr(math, name)
    arities = {
        "sqrt": 1, "floor": 1, "ceil": 1, "abs": 1,
        "round": (1, 2), "min": (1, 10000), "max": (1, 10000),
        "pow": 2,
    }
    if name not in arities:
        raise StandardLibraryError(f"Unknown math function '{name}'", code="E3001", hint="Check the math module API for supported functions.")
    expected = arities[name]
    if isinstance(expected, tuple):
        _arity(f"math.{name}", args, *expected)
    else:
        _arity(f"math.{name}", args, expected)
    for value in args:
        _number(f"math.{name}", value)
    if name == "round" and len(args) == 2 and type(args[1]) is not int:
        raise StandardLibraryError("math.round() digits must be an integer", code="E3003", hint="Pass an integer as the optional digits argument.")
    try:
        return getattr(math, name)(*args) if name in ("sqrt", "floor", "ceil") else {
            "abs": abs, "round": round, "min": min, "max": max, "pow": pow
        }[name](*args)
    except (ValueError, OverflowError, ZeroDivisionError, TypeError):
        raise StandardLibraryError(
            f"math.{name}(): invalid operation for the supplied arguments",
            code="E3004",
            hint="Check the mathematical domain and the values supplied.",
        ) from None


def _string_module(name, args):
    arities = {
        "upper": 1, "lower": 1, "trim": 1, "split": (1, 2),
        "contains": 2, "starts_with": 2, "ends_with": 2,
        "replace": 3, "join": 2,
    }
    if name not in arities:
        raise StandardLibraryError(f"Unknown string function '{name}'", code="E3001", hint="Check the string module API for supported functions.")
    expected = arities[name]
    _arity(f"string.{name}", args, *expected) if isinstance(expected, tuple) else _arity(f"string.{name}", args, expected)
    if name == "join":
        separator, values = args
        _string("string.join", separator)
        _array("string.join", values)
        if any(type(item) is not str for item in values):
            raise StandardLibraryError("string.join() array items must be strings", code="E3003", hint="Provide an array containing only strings.")
        if len(values) > MAX_COLLECTION_ITEMS:
            raise StandardLibraryError("string.join() array exceeds 100000 item limit", code="E3009", hint="Pass no more than 100000 strings to string.join().")
        result_length = max(0, len(values) - 1) * len(separator) + sum(map(len, values))
        if result_length > MAX_STRING_LENGTH:
            raise StandardLibraryError("string.join() result exceeds 1000000 character limit", code="E3009", hint="Keep the joined string at or below 1000000 characters.")
        return separator.join(values)
    _string(f"string.{name}", args[0])
    value = args[0]
    if name == "upper": return value.upper()
    if name == "lower": return value.lower()
    if name == "trim": return value.strip()
    if name == "split":
        if len(args) == 1:
            result = value.split()
        else:
            _string("string.split", args[1])
            if not args[1]:
                raise StandardLibraryError("string.split() separator cannot be empty", code="E3004", hint="Provide a non-empty separator or omit it.")
            if value.count(args[1]) >= MAX_COLLECTION_ITEMS:
                raise StandardLibraryError("string.split() result exceeds 100000 item limit", code="E3009", hint="Split the text into no more than 100000 items.")
            result = value.split(args[1])
        if len(result) > MAX_COLLECTION_ITEMS:
            raise StandardLibraryError("string.split() result exceeds 100000 item limit", code="E3009", hint="Split the text into no more than 100000 items.")
        return result
    if name in ("contains", "starts_with", "ends_with"):
        _string(f"string.{name}", args[1])
        part = args[1]
        if name == "contains": return part in value
        if name == "starts_with": return value.startswith(part)
        return value.endswith(part)
    old, new = args[1:]
    _string("string.replace", old)
    _string("string.replace", new)
    if not old:
        raise StandardLibraryError("string.replace() search string cannot be empty", code="E3004", hint="Provide a non-empty search string.")
    result_length = len(value) + max(0, value.count(old)) * (len(new) - len(old))
    if result_length > MAX_STRING_LENGTH:
        raise StandardLibraryError("string.replace() result exceeds 1000000 character limit", code="E3009", hint="Keep the replacement result at or below 1000000 characters.")
    return value.replace(old, new)


def _list(name, args):
    arities = {"len": 1, "push": 2, "pop": 1, "sort": 1, "reverse": 1,
               "contains": 2, "index_of": 2, "copy": 1}
    if name not in arities:
        raise StandardLibraryError(f"Unknown list function '{name}'", code="E3001", hint="Check the list module API for supported functions.")
    _arity(f"list.{name}", args, arities[name])
    values = args[0]
    _array(f"list.{name}", values)
    if name == "len": return len(values)
    if name == "push":
        if len(values) >= MAX_COLLECTION_ITEMS:
            raise StandardLibraryError("list.push() array exceeds 100000 item limit", code="E3009", hint="Keep arrays at or below 100000 items.")
        values.append(args[1])
        return len(values)
    if name == "pop":
        if not values: raise StandardLibraryError("list.pop() cannot pop an empty array", code="E3004", hint="Check that the array contains at least one item before calling pop().")
        return values.pop()
    if name == "sort":
        try: values.sort()
        except TypeError: raise StandardLibraryError("list.sort() requires comparable items", code="E3004", hint="Use an array whose items can be compared with each other.") from None
        return values
    if name == "reverse":
        values.reverse()
        return values
    if name == "contains": return args[1] in values
    if name == "index_of":
        try: return values.index(args[1])
        except ValueError: return -1
    return values.copy()


def _random(name, args):
    if name == "randint":
        _arity("random.randint", args, 2)
        if any(type(v) is not int for v in args):
            raise StandardLibraryError("random.randint() requires integer bounds", code="E3003", hint="Pass two integer bounds.")
        if args[0] > args[1]:
            raise StandardLibraryError("random.randint() minimum exceeds maximum", code="E3004", hint="Ensure the minimum bound is less than or equal to the maximum.")
        return random.randint(*args)
    if name == "choice":
        _arity("random.choice", args, 1)
        _array("random.choice", args[0])
        if not args[0]: raise StandardLibraryError("random.choice() requires a non-empty array", code="E3004", hint="Pass an array containing at least one item.")
        return random.choice(args[0])
    raise StandardLibraryError(f"Unknown random function '{name}'", code="E3001", hint="Check the random module API for supported functions.")


def _reject_json_constant(value):
    raise ValueError(value)


def _json(name, args):
    if name == "stringify":
        _arity("json.stringify", args, 1)
        try: return json.dumps(args[0], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError, RecursionError): raise StandardLibraryError("json.stringify() received an unsupported value", code="E3006", hint="Serialize only JSON-compatible values and avoid circular references.") from None
    if name == "parse":
        _arity("json.parse", args, 1)
        _string("json.parse", args[0])
        try:
            return json.loads(
                args[0],
                parse_constant=_reject_json_constant,
            )
        except (json.JSONDecodeError, ValueError, RecursionError) as error:
            if isinstance(error, json.JSONDecodeError):
                detail = f"line {error.lineno}, column {error.colno}"
            else:
                detail = f"invalid constant {error}"
            raise StandardLibraryError(f"json.parse(): invalid JSON ({detail})", code="E3006", hint="Check the JSON syntax, quotation marks, commas, and nesting.") from None
    raise StandardLibraryError(f"Unknown json function '{name}'", code="E3001", hint="Use json.parse() or json.stringify().")


def _time(name, args):
    _arity(f"time.{name}", args, 0)
    if name == "unix": return int(time.time())
    if name == "unix_ms": return int(time.time() * 1000)
    if name == "iso": return datetime.datetime.now(datetime.timezone.utc).isoformat()
    raise StandardLibraryError(f"Unknown time function '{name}'", code="E3001", hint="Check the time module API for supported functions.")


def _collections(name, args):
    if name == "unique":
        _arity("collections.unique", args, 1)
        _array("collections.unique", args[0])
        result = []
        seen_hashable = set()
        seen_unhashable = []
        try:
            for item in args[0]:
                try:
                    hash(item)
                except TypeError:
                    if item not in seen_unhashable:
                        seen_unhashable.append(item)
                        result.append(item)
                else:
                    if item not in seen_hashable:
                        seen_hashable.add(item)
                        result.append(item)
        except RecursionError:
            raise StandardLibraryError(
                "collections.unique() could not compare recursively nested values",
                code="E3004",
                hint="Avoid cyclic or excessively nested values when comparing collection items.",
            ) from None
        return result
    if name == "count":
        _arity("collections.count", args, 2)
        _array("collections.count", args[0])
        try:
            return args[0].count(args[1])
        except RecursionError:
            raise StandardLibraryError(
                "collections.count() could not compare recursively nested values",
                code="E3004",
                hint="Avoid cyclic or excessively nested values when comparing collection items.",
            ) from None
    raise StandardLibraryError(f"Unknown collections function '{name}'", code="E3001", hint="Check the collections module API for supported functions.")


def _network(name, args):
    _arity(f"network.{name}", args, 0)
    if name == "hostname":
        try:
            return socket.gethostname()
        except OSError:
            raise StandardLibraryError(
                "network.hostname(): host name is unavailable",
                code="E3010",
                hint="Check whether the operating system can provide the host name.",
            ) from None
    if name == "interfaces":
        try:
            return [interface_name for _, interface_name in socket.if_nameindex()]
        except (AttributeError, OSError):
            raise StandardLibraryError(
                "network.interfaces(): interface information is unavailable",
                code="E3010",
                hint="The current platform may not expose interface enumeration.",
            ) from None
    if name == "local_ip":
        probe = None
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # UDP connect selects the route without sending application data.
            probe.connect(("192.0.2.1", 80))
            address = probe.getsockname()[0]
            if not address or address == "0.0.0.0":
                raise OSError("no usable local IPv4 address")
            return address
        except OSError:
            raise StandardLibraryError(
                "network.local_ip(): no active IPv4 route is available",
                code="E3010",
                hint="Connect to a network and try again. This reports the route-selected local IPv4 address, not necessarily a Wi-Fi address.",
            ) from None
        finally:
            if probe is not None:
                probe.close()
    raise StandardLibraryError(
        f"Unknown network function '{name}'",
        code="E3001",
        hint="Use network.hostname(), network.interfaces(), or network.local_ip().",
    )



def _device(name, args):
    _arity(f"device.{name}", args, 0)
    if name == "name":
        try:
            return socket.gethostname()
        except OSError:
            return None
    if name == "manufacturer" or name == "model" or name == "manufacture_date":
        # These values have no portable, trustworthy Python standard-library source.
        return None
    if name == "device_type":
        if callable(getattr(sys, "getandroidapilevel", None)):
            return "mobile"
        system = platform.system().lower()
        if system in ("windows", "darwin"):
            return "desktop"
        return "unknown"
    if name == "os_name":
        return platform.system() or "unknown"
    if name == "os_version":
        return platform.release() or None
    if name == "cpu_architecture":
        return platform.machine() or "unknown"
    if name == "cpu_count":
        return os.cpu_count()
    if name == "ram_total":
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            if type(pages) is int and type(page_size) is int and pages > 0 and page_size > 0:
                return pages * page_size
        except (AttributeError, OSError, ValueError):
            pass
        return None
    if name == "storage_total":
        try:
            return shutil.disk_usage(Path.cwd()).total
        except OSError:
            return None
    raise StandardLibraryError(
        f"Unknown device function '{name}'",
        code="E3001",
        hint="Check the device module API for supported functions.",
    )


MODULES = {
    "math": (_math, {"pi": math.pi, "e": math.e}),
    "string": (_string_module, {}),
    "list": (_list, {}),
    "random": (_random, {}),
    "json": (_json, {}),
    "time": (_time, {}),
    "collections": (_collections, {}),
    "network": (_network, {}),
    "device": (_device, {}),
    "system": (None, {
        "name": platform.system(),
        "platform": sys.platform,
        "architecture": platform.machine() or "unknown",
        "version": platform.python_version(),
        "implementation": platform.python_implementation(),
    }),
    "io": (None, {}),
    "file": (None, {}),
}


class StandardModule:
    def __init__(self, name, input_fn=input, output=print, stringify=str, file_root=None):
        if name not in MODULES:
            raise StandardLibraryError(f"Unknown standard module '{name}'", code="E3001", hint="Import a module listed in the Thangix standard-library documentation.")
        self.name = name
        self.function, self.constants = MODULES[name]
        self.input_fn = input_fn
        self.output = output
        self.stringify = stringify
        self.file_root = Path(file_root or Path.cwd()).resolve()

    def get(self, name):
        if name in self.constants:
            return self.constants[name]
        raise StandardLibraryError(f"Module '{self.name}' has no member '{name}'", code="E3001", hint="Check the module name and its documented members.")

    def call(self, name, arguments):
        if self.name == "io":
            return self._call_io(name, arguments)
        if self.name == "file":
            return self._call_file(name, arguments)
        if self.function is None:
            raise StandardLibraryError(f"Module '{self.name}' has no functions", code="E3001", hint="Use one of the documented constants or functions for this module.")
        return self.function(name, arguments)

    def _call_io(self, name, arguments):
        if name == "print":
            try:
                self.output(" ".join(self.stringify(value) for value in arguments))
            except OSError:
                raise StandardLibraryError(
                    "io.print(): output is unavailable",
                    code="E3005",
                    hint="Run the program in an environment that accepts standard output.",
                ) from None
            return None
        if name in ("read_line", "read_number"):
            _arity(f"io.{name}", arguments, 0, 1)
            prompt = arguments[0] if arguments else ""
            _string(f"io.{name}", prompt)
            try:
                value = self.input_fn(prompt)
            except (EOFError, OSError):
                raise StandardLibraryError(f"io.{name}(): input is unavailable", code="E3005", hint="Run the program in an environment that provides standard input.") from None
            _string(f"io.{name} input", value)
            if name == "read_line":
                return value
            try:
                number = int(value) if value.strip().lstrip("+-").isdigit() else float(value)
            except ValueError:
                raise StandardLibraryError("io.read_number(): input is not a valid number", code="E3005", hint="Enter a valid integer or decimal number.") from None
            if type(number) is float and not math.isfinite(number):
                raise StandardLibraryError("io.read_number(): number must be finite", code="E3004", hint="Enter a finite integer or decimal value, not NaN or infinity.")
            return number
        raise StandardLibraryError(f"Unknown io function '{name}'", code="E3001", hint="Use io.print(), io.read_line(), or io.read_number().")

    def _file_path(self, value):
        _string("file path", value)
        relative = Path(value)
        windows_relative = PureWindowsPath(value)
        if (
            not value
            or relative.is_absolute()
            or windows_relative.is_absolute()
            or bool(windows_relative.drive)
            or "\x00" in value
        ):
            raise StandardLibraryError(
                "file path must stay inside the Thangix data directory",
                code="E3007",
                hint="Use a relative file path inside .thangix_data; absolute paths and parent traversal are blocked.",
            )
        parts = tuple(value.replace("\\", "/").split("/"))
        if any(part in ("", ".", "..") for part in parts):
            raise StandardLibraryError(
                "file path must stay inside the Thangix data directory",
                code="E3007",
                hint="Use a normalized relative file path without empty, current-directory, or parent-directory segments.",
            )
        return parts

    def _file_open_fd(self, value, mode):
        """Open a sandbox file using directory-relative handles and no-follow checks."""
        parts = self._file_path(value)
        if os.name == "nt":
            return self._windows_file_open(parts, mode)

        import errno
        import stat

        required = ("O_NOFOLLOW", "O_DIRECTORY")
        if any(not hasattr(os, flag) for flag in required) or not any(getattr(function, "__name__", None) == "open" for function in os.supports_dir_fd):
            raise StandardLibraryError(
                "file sandbox: secure file operations are unavailable on this platform",
                code="E3008",
                hint="This platform lacks the directory-handle and no-follow primitives required for safe sandbox access.",
            )

        directory_fds = []
        fd = None
        try:
            root_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            if hasattr(os, "O_CLOEXEC"):
                root_flags |= os.O_CLOEXEC
            base_fd = os.open(str(self.file_root), root_flags)
            directory_fds.append(base_fd)
            try:
                os.mkdir(".thangix_data", mode=0o700, dir_fd=base_fd)
            except FileExistsError:
                pass
            try:
                current_fd = os.open(".thangix_data", root_flags, dir_fd=base_fd)
            except OSError as error:
                if error.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise StandardLibraryError("Thangix data directory cannot be a symbolic link", code="E3007", hint="Use a normal .thangix_data directory, not a symbolic link.") from None
                raise
            directory_fds.append(current_fd)

            for part in parts[:-1]:
                try:
                    current_fd = os.open(part, root_flags, dir_fd=current_fd)
                except OSError as error:
                    if error.errno in (errno.ELOOP, errno.ENOTDIR):
                        raise StandardLibraryError("symbolic links are not allowed in file paths", code="E3007", hint="Use regular directories inside .thangix_data without symbolic links.") from None
                    raise
                directory_fds.append(current_fd)

            flags = os.O_NOFOLLOW
            if hasattr(os, "O_CLOEXEC"):
                flags |= os.O_CLOEXEC
            if hasattr(os, "O_NONBLOCK"):
                flags |= os.O_NONBLOCK
            if mode in ("read", "exists"):
                flags |= os.O_RDONLY
            elif mode == "write":
                flags |= os.O_WRONLY | os.O_CREAT
            elif mode == "append":
                flags |= os.O_WRONLY | os.O_CREAT | os.O_APPEND
            else:
                raise ValueError("invalid sandbox open mode")

            try:
                fd = os.open(parts[-1], flags, 0o600, dir_fd=current_fd)
            except FileNotFoundError:
                if mode == "exists":
                    return None
                raise
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                os.close(fd)
                fd = None
                raise StandardLibraryError(
                    "file operation target is not a regular file",
                    code="E3008",
                    hint="Choose a regular file name inside .thangix_data.",
                )
            result_fd = fd
            fd = None
            return result_fd
        except StandardLibraryError:
            raise
        except FileNotFoundError:
            if mode == "read":
                raise StandardLibraryError("file.read_text(): file does not exist", code="E3008", hint="Create the file with file.write_text() or check its name.") from None
            if mode == "exists":
                return None
            raise StandardLibraryError("file sandbox: unable to safely open the requested file", code="E3008", hint="Check the file path and permissions.") from None
        except OSError as error:
            if error.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1)):
                raise StandardLibraryError("symbolic links are not allowed in file paths", code="E3007", hint="Use a regular file path inside .thangix_data without symbolic links.") from None
            raise StandardLibraryError(
                "file sandbox: unable to safely open the requested file",
                code="E3008",
                hint="Check the file path, permissions, and platform file-sandbox support.",
            ) from None
        finally:
            if fd is not None:
                os.close(fd)
            for directory_fd in reversed(directory_fds):
                os.close(directory_fd)

    def _windows_file_open(self, parts, mode):
        # Open the reparse point itself, inspect the resulting handle, and only
        # then expose the handle to Python for reading or writing.
        import ctypes
        import msvcrt
        import ntpath
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.argtypes = (
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        )
        create_file.restype = wintypes.HANDLE
        get_info = kernel32.GetFileInformationByHandleEx
        get_info.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
        get_info.restype = wintypes.BOOL
        get_final = kernel32.GetFinalPathNameByHandleW
        get_final.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
        get_final.restype = wintypes.DWORD
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = (wintypes.HANDLE,)
        close_handle.restype = wintypes.BOOL
        set_file_info = kernel32.SetFileInformationByHandle
        set_file_info.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
        set_file_info.restype = wintypes.BOOL

        class FileDispositionInfo(ctypes.Structure):
            _fields_ = [("DeleteFile", wintypes.BOOL)]

        class FileAttributeTagInfo(ctypes.Structure):
            _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]

        invalid = ctypes.c_void_p(-1).value
        FILE_READ_ATTRIBUTES = 0x0080
        DELETE_ACCESS = 0x00010000
        GENERIC_READ = 0x80000000
        GENERIC_WRITE = 0x40000000
        FILE_SHARE = 0x1 | 0x2
        CREATE_NEW = 1
        OPEN_EXISTING = 3
        FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
        FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
        FILE_ATTRIBUTE_DIRECTORY = 0x10
        FILE_ATTRIBUTE_REPARSE_POINT = 0x400
        FileAttributeTagInfoClass = 9
        FILE_NAME_NORMALIZED = 0
        VOLUME_NAME_DOS = 0

        def open_handle(path, access, disposition, directory=False):
            flags = FILE_FLAG_OPEN_REPARSE_POINT
            if directory:
                flags |= FILE_FLAG_BACKUP_SEMANTICS
            ctypes.set_last_error(0)
            handle = create_file(
                str(path), access, FILE_SHARE, None, disposition, flags, None
            )
            if handle == invalid:
                raise OSError(ctypes.get_last_error(), "CreateFileW failed")
            return handle

        def attributes(handle):
            info = FileAttributeTagInfo()
            if not get_info(handle, FileAttributeTagInfoClass, ctypes.byref(info), ctypes.sizeof(info)):
                raise OSError(ctypes.get_last_error(), "GetFileInformationByHandleEx failed")
            return info.FileAttributes

        def final_path(handle):
            size = get_final(handle, None, 0, FILE_NAME_NORMALIZED | VOLUME_NAME_DOS)
            if not size:
                raise OSError(ctypes.get_last_error(), "GetFinalPathNameByHandleW failed")
            buffer = ctypes.create_unicode_buffer(size + 1)
            if not get_final(handle, buffer, len(buffer), FILE_NAME_NORMALIZED | VOLUME_NAME_DOS):
                raise OSError(ctypes.get_last_error(), "GetFinalPathNameByHandleW failed")
            return buffer.value.rstrip("\\/")

        root_handle = file_handle = None
        fd = None
        file_created = False
        parent_handles = []
        try:
            root_path = self.file_root / ".thangix_data"
            try:
                os.mkdir(root_path)
            except FileExistsError:
                pass
            root_handle = open_handle(root_path, FILE_READ_ATTRIBUTES, OPEN_EXISTING, True)
            root_attrs = attributes(root_handle)
            if not (root_attrs & FILE_ATTRIBUTE_DIRECTORY) or (root_attrs & FILE_ATTRIBUTE_REPARSE_POINT):
                raise StandardLibraryError(
                    "Thangix data directory cannot be a symbolic link or reparse point",
                    code="E3007",
                    hint="Use a normal .thangix_data directory, not a symbolic link or junction.",
                )
            canonical_root = ntpath.normcase(final_path(root_handle))
            parent_path = root_path
            for part in parts[:-1]:
                parent_path = parent_path / part
                parent_handle = open_handle(parent_path, FILE_READ_ATTRIBUTES, OPEN_EXISTING, True)
                parent_handles.append(parent_handle)
                parent_attrs = attributes(parent_handle)
                if not (parent_attrs & FILE_ATTRIBUTE_DIRECTORY) or (parent_attrs & FILE_ATTRIBUTE_REPARSE_POINT):
                    raise StandardLibraryError(
                        "symbolic links or reparse points are not allowed in parent directories",
                        code="E3007",
                        hint="Use regular directories inside .thangix_data without links or junctions.",
                    )
            target_path = parent_path / parts[-1]
            if mode in ("read", "exists"):
                file_handle = open_handle(target_path, GENERIC_READ, OPEN_EXISTING)
            else:
                try:
                    file_handle = open_handle(target_path, GENERIC_WRITE, OPEN_EXISTING)
                except OSError as open_error:
                    open_code = getattr(open_error, "winerror", None) or open_error.errno
                    if open_code not in (2, 3):
                        raise
                    try:
                        file_handle = open_handle(
                            target_path, GENERIC_WRITE | DELETE_ACCESS, CREATE_NEW
                        )
                        file_created = True
                    except OSError as create_error:
                        create_code = getattr(create_error, "winerror", None) or create_error.errno
                        if create_code not in (80, 183):
                            raise
                        file_handle = open_handle(target_path, GENERIC_WRITE, OPEN_EXISTING)
            attrs = attributes(file_handle)
            if attrs & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT):
                raise StandardLibraryError(
                    "symbolic links or reparse points are not allowed; target must be a regular file",
                    code="E3007",
                    hint="Choose a regular file name inside .thangix_data without links or directories.",
                )
            canonical_target = ntpath.normcase(final_path(file_handle))
            if not canonical_target.startswith(canonical_root + "\\"):
                raise StandardLibraryError(
                    "symbolic link or reparse point escapes the Thangix data directory",
                    code="E3007",
                    hint="Use a regular file directly inside .thangix_data.",
                )
            os_flags = os.O_RDONLY if mode in ("read", "exists") else os.O_WRONLY
            if mode == "append":
                os_flags |= os.O_APPEND
            os_flags |= getattr(os, "O_BINARY", 0)
            fd = msvcrt.open_osfhandle(int(file_handle), os_flags)
            file_handle = None
            return fd
        except StandardLibraryError:
            raise
        except OSError as error:
            win_error = getattr(error, "winerror", None) or error.errno or ctypes.get_last_error()
            if mode == "exists" and win_error in (2, 3):
                return None
            if mode == "read" and win_error in (2, 3):
                raise StandardLibraryError("file.read_text(): file does not exist", code="E3008", hint="Create the file with file.write_text() or check its name.") from None
            raise StandardLibraryError(
                "file sandbox: unable to safely open the requested file",
                code="E3008",
                hint="Check the file path, permissions, and Windows reparse-point support.",
            ) from None
        except ValueError:
            raise StandardLibraryError(
                "file sandbox: unable to safely open the requested file",
                code="E3008",
                hint="Check the file path, permissions, and Windows reparse-point support.",
            ) from None
        finally:
            if fd is None and file_handle is not None:
                if file_created:
                    disposition_info = FileDispositionInfo(True)
                    set_file_info(
                        file_handle, 4, ctypes.byref(disposition_info),
                        ctypes.sizeof(disposition_info),
                    )
                close_handle(file_handle)
            for parent_handle in reversed(parent_handles):
                close_handle(parent_handle)
            if root_handle is not None:
                close_handle(root_handle)

    def _call_file(self, name, arguments):
        if name == "exists":
            _arity("file.exists", arguments, 1)
            try:
                fd = self._file_open_fd(arguments[0], "exists")
                if fd is None:
                    return False
                os.close(fd)
                return True
            except StandardLibraryError:
                raise
            except OSError:
                return False
        if name == "read_text":
            _arity("file.read_text", arguments, 1)
            fd = self._file_open_fd(arguments[0], "read")
            try:
                stream = os.fdopen(fd, "rb")
                fd = None
                with stream:
                    content = stream.read(1_000_001)
                if len(content) > 1_000_000:
                    raise StandardLibraryError("file.read_text(): file exceeds 1 MB limit", code="E3009", hint="Use a text file no larger than 1 MB.")
                return content.decode("utf-8")
            except FileNotFoundError:
                raise StandardLibraryError("file.read_text(): file does not exist", code="E3008", hint="Create the file with file.write_text() or check its name.") from None
            except (OSError, UnicodeDecodeError):
                if fd is not None:
                    os.close(fd)
                raise StandardLibraryError("file.read_text(): unable to read UTF-8 text file", code="E3008", hint="Check that the file exists, is readable, and contains valid UTF-8 text.") from None
        if name in ("write_text", "append_text"):
            _arity(f"file.{name}", arguments, 2)
            _string(f"file.{name}", arguments[1])
            text = arguments[1]
            encoded_size = len(text.encode("utf-8"))
            if encoded_size > 1_000_000:
                raise StandardLibraryError(f"file.{name}(): text exceeds 1 MB limit", code="E3009", hint="Write no more than 1 MB of UTF-8 text per file.")
            fd = self._file_open_fd(arguments[0], "append" if name == "append_text" else "write")
            try:
                info = os.fstat(fd)
                if name == "append_text":
                    if info.st_size + encoded_size > 1_000_000:
                        raise StandardLibraryError("file.append_text(): file exceeds 1 MB limit", code="E3009", hint="Keep the resulting file at or below 1 MB.")
                else:
                    os.ftruncate(fd, 0)
                stream = os.fdopen(fd, "a" if name == "append_text" else "w", encoding="utf-8")
                fd = None
                with stream:
                    stream.write(text)
                return len(text)
            except StandardLibraryError:
                if fd is not None:
                    os.close(fd)
                raise
            except OSError:
                if fd is not None:
                    os.close(fd)
                raise StandardLibraryError(f"file.{name}(): unable to write file", code="E3008", hint="Check the file path and available write permissions.") from None
        raise StandardLibraryError(f"Unknown file function '{name}'", code="E3001", hint="Use one of the documented file functions.")

