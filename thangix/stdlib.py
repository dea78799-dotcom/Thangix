import datetime
import json
import math
import platform
from pathlib import Path, PureWindowsPath
import random
import time

from .host_bridge import HostBridgeError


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


MODULES = {
    "math": (_math, {"pi": math.pi, "e": math.e}),
    "string": (_string_module, {}),
    "list": (_list, {}),
    "random": (_random, {}),
    "json": (_json, {}),
    "time": (_time, {}),
    "collections": (_collections, {}),
    "system": (None, {
        "name": platform.system(),
        "version": platform.python_version(),
        "implementation": platform.python_implementation(),
    }),
    "io": (None, {}),
    "file": (None, {}),
    "web": (None, {}),
    "gui": (None, {}),
}


class StandardModule:
    def __init__(self, name, input_fn=input, output=print, stringify=str, file_root=None, host_bridge=None):
        if name not in MODULES:
            raise StandardLibraryError(f"Unknown standard module '{name}'", code="E3001", hint="Import a module listed in the Thangix standard-library documentation.")
        self.name = name
        self.function, self.constants = MODULES[name]
        self.input_fn = input_fn
        self.output = output
        self.stringify = stringify
        self.file_root = Path(file_root or Path.cwd()).resolve()
        self.host_bridge = host_bridge

    def get(self, name):
        if name in self.constants:
            return self.constants[name]
        raise StandardLibraryError(f"Module '{self.name}' has no member '{name}'", code="E3001", hint="Check the module name and its documented members.")

    def call(self, name, arguments):
        if self.name == "io":
            return self._call_io(name, arguments)
        if self.name == "file":
            return self._call_file(name, arguments)
        if self.name == "web":
            return self._call_web(name, arguments)
        if self.name == "gui":
            return self._call_gui(name, arguments)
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
            relative.is_absolute()
            or windows_relative.is_absolute()
            or bool(windows_relative.drive)
            or ".." in relative.parts
            or ".." in windows_relative.parts
            or "\x00" in value
        ):
            raise StandardLibraryError("file path must stay inside the Thangix data directory", code="E3007", hint="Use a relative file name inside .thangix_data; parent traversal and absolute paths are blocked.")
        root = self.file_root / ".thangix_data"
        if root.is_symlink():
            raise StandardLibraryError("Thangix data directory cannot be a symbolic link", code="E3007", hint="Use a normal .thangix_data directory, not a symbolic link.")
        try:
            root.mkdir(parents=True, exist_ok=True)
            root = root.resolve()
            candidate = root
            for part in relative.parts:
                candidate = candidate / part
                if candidate.is_symlink():
                    raise StandardLibraryError(
                        "symbolic links are not allowed in file paths",
                        code="E3007",
                        hint="Use a regular file path inside .thangix_data without symbolic links.",
                    )
            target = candidate.resolve()
            target.relative_to(root)
        except StandardLibraryError:
            raise
        except (OSError, ValueError):
            raise StandardLibraryError("file path must stay inside the Thangix data directory", code="E3007", hint="Use a relative file name inside .thangix_data; parent traversal and absolute paths are blocked.") from None
        return target

    def _call_file(self, name, arguments):
        if name == "exists":
            _arity("file.exists", arguments, 1)
            return self._file_path(arguments[0]).is_file()
        if name == "read_text":
            _arity("file.read_text", arguments, 1)
            target = self._file_path(arguments[0])
            try:
                if not target.is_file():
                    raise StandardLibraryError("file.read_text(): file does not exist", code="E3008", hint="Create the file with file.write_text() or check its name.")
                with target.open("rb") as stream:
                    content = stream.read(1_000_001)
                if len(content) > 1_000_000:
                    raise StandardLibraryError("file.read_text(): file exceeds 1 MB limit", code="E3009", hint="Use a text file no larger than 1 MB.")
                return content.decode("utf-8")
            except (OSError, UnicodeDecodeError):
                raise StandardLibraryError("file.read_text(): unable to read UTF-8 text file", code="E3008", hint="Check that the file exists, is readable, and contains valid UTF-8 text.") from None
        if name in ("write_text", "append_text"):
            _arity(f"file.{name}", arguments, 2)
            target = self._file_path(arguments[0])
            _string(f"file.{name}", arguments[1])
            encoded_size = len(arguments[1].encode("utf-8"))
            if encoded_size > 1_000_000:
                raise StandardLibraryError(f"file.{name}(): text exceeds 1 MB limit", code="E3009", hint="Write no more than 1 MB of UTF-8 text per file.")
            try:
                if target.exists() and not target.is_file():
                    raise StandardLibraryError(f"file.{name}(): target is not a file", code="E3008", hint="Choose a regular file name inside .thangix_data.")
                if name == "append_text":
                    existing_size = target.stat().st_size if target.exists() else 0
                    if existing_size + encoded_size > 1_000_000:
                        raise StandardLibraryError("file.append_text(): file exceeds 1 MB limit", code="E3009", hint="Keep the resulting file at or below 1 MB.")
                    with target.open("a", encoding="utf-8") as stream:
                        stream.write(arguments[1])
                else:
                    target.write_text(arguments[1], encoding="utf-8")
                return len(arguments[1])
            except OSError:
                raise StandardLibraryError(f"file.{name}(): unable to write file", code="E3008", hint="Check the file path and available write permissions.") from None
        raise StandardLibraryError(f"Unknown file function '{name}'", code="E3001", hint="Use one of the documented file functions.")

    def _host_call(self, callback):
        if self.host_bridge is None:
            raise StandardLibraryError(
                "This operation requires a host adapter",
                code="E3005",
                hint="Embed Thangix with a trusted HostBridge and explicitly granted capabilities.",
            )
        try:
            return callback()
        except HostBridgeError as error:
            raise StandardLibraryError(str(error), code=error.code, hint=error.hint) from None

    @staticmethod
    def _ui_identifier(name, value):
        _string(name, value)
        if (
            not 1 <= len(value) <= 64
            or not value[0].isascii()
            or not value[0].isalpha()
            or any(not (ch.isascii() and (ch.isalnum() or ch in "_-")) for ch in value)
        ):
            raise StandardLibraryError(
                f"{name} must be a 1-64 character ASCII identifier",
                code="E3004",
                hint="Start with an ASCII letter and use only letters, numbers, underscores, or hyphens.",
            )

    @staticmethod
    def _ui_text(name, value, maximum=MAX_STRING_LENGTH):
        _string(name, value)
        if len(value) > maximum:
            raise StandardLibraryError(
                f"{name} exceeds {maximum} character limit",
                code="E3009",
                hint=f"Keep {name} at or below {maximum} characters.",
            )

    def _call_web(self, name, arguments):
        if name == "create":
            _arity("web.create", arguments, 1)
            self._ui_text("web.create title", arguments[0], 256)
            if not arguments[0]:
                raise StandardLibraryError("web.create() title cannot be empty", code="E3004")
            return self._host_call(lambda: self.host_bridge.create_web_app(arguments[0]))
        if name in ("set_html", "set_css", "set_javascript"):
            _arity(f"web.{name}", arguments, 2)
            _string(f"web.{name}", arguments[0])
            self._ui_text(f"web.{name} source", arguments[1])
            return self._host_call(
                lambda: self.host_bridge.web_operation(name, arguments[0], arguments[1])
            )
        if name in ("show", "close", "next_event"):
            _arity(f"web.{name}", arguments, 1)
            _string(f"web.{name}", arguments[0])
            return self._host_call(
                lambda: self.host_bridge.web_operation(name, arguments[0])
            )
        raise StandardLibraryError(
            f"Unknown web function '{name}'",
            code="E3001",
            hint="Use create, set_html, set_css, set_javascript, show, close, or next_event.",
        )

    def _call_gui(self, name, arguments):
        if name == "create_window":
            _arity("gui.create_window", arguments, 3)
            self._ui_text("gui.create_window title", arguments[0], 256)
            if not arguments[0]:
                raise StandardLibraryError("gui.create_window() title cannot be empty", code="E3004")
            for dimension in arguments[1:]:
                if type(dimension) is not int or not 1 <= dimension <= 4096:
                    raise StandardLibraryError(
                        "gui.create_window() width and height must be integers from 1 to 4096",
                        code="E3004",
                        hint="Pass positive integer window dimensions no greater than 4096.",
                    )
            return self._host_call(
                lambda: self.host_bridge.create_window(arguments[0], arguments[1], arguments[2])
            )
        if name in ("label", "button", "text_input", "webview", "set_text", "set_enabled"):
            _arity(f"gui.{name}", arguments, 3)
            _string(f"gui.{name}", arguments[0])
            self._ui_identifier(f"gui.{name} widget id", arguments[1])
            if name == "set_enabled":
                if type(arguments[2]) is not bool:
                    raise StandardLibraryError("gui.set_enabled() requires a boolean value", code="E3003")
            elif name == "webview":
                _string("gui.webview app handle", arguments[2])
            else:
                self._ui_text(f"gui.{name} text", arguments[2], 4096 if name in ("button", "text_input") else MAX_STRING_LENGTH)
            return self._host_call(
                lambda: self.host_bridge.gui_operation(name, arguments[0], arguments[1], arguments[2])
            )
        if name in ("show", "close", "next_event"):
            _arity(f"gui.{name}", arguments, 1)
            _string(f"gui.{name} window handle", arguments[0])
            return self._host_call(
                lambda: self.host_bridge.gui_operation(name, arguments[0])
            )
        if name == "wait_event":
            _arity("gui.wait_event", arguments, 2)
            _string("gui.wait_event window handle", arguments[0])
            timeout = arguments[1]
            if type(timeout) is not int or not 0 <= timeout <= 30000:
                raise StandardLibraryError(
                    "gui.wait_event() timeout must be an integer from 0 to 30000 milliseconds",
                    code="E3004",
                    hint="Use a timeout between 0 and 30000 milliseconds.",
                )
            return self._host_call(
                lambda: self.host_bridge.gui_operation(name, arguments[0], timeout)
            )
        raise StandardLibraryError(
            f"Unknown gui function '{name}'",
            code="E3001",
            hint="Use create_window, label, button, text_input, webview, set_text, set_enabled, show, close, next_event, or wait_event.",
        )
