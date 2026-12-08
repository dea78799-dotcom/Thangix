import datetime
import json
import math
import platform
from pathlib import Path
import random
import time


MAX_COLLECTION_ITEMS = 100_000
MAX_STRING_LENGTH = 1_000_000


class StandardLibraryError(Exception):
    pass


def _arity(name, args, minimum, maximum=None):
    maximum = minimum if maximum is None else maximum
    if not minimum <= len(args) <= maximum:
        expected = str(minimum) if minimum == maximum else f"{minimum} to {maximum}"
        raise StandardLibraryError(
            f"{name}() expects {expected} argument(s), got {len(args)}"
        )


def _number(name, value):
    if type(value) not in (int, float):
        raise StandardLibraryError(f"{name}() requires a number")


def _string(name, value):
    if type(value) is not str:
        raise StandardLibraryError(f"{name}() requires a string")
    if len(value) > MAX_STRING_LENGTH:
        raise StandardLibraryError(f"{name}() string exceeds execution limit (1 MB)")


def _array(name, value):
    if type(value) is not list:
        raise StandardLibraryError(f"{name}() requires an array")
    if len(value) > MAX_COLLECTION_ITEMS:
        raise StandardLibraryError(f"{name}() array exceeds execution limit (100,000 items)")


def _math(name, args):
    if name in ("pi", "e"):
        if args:
            raise StandardLibraryError(f"math.{name} is a constant")
        return getattr(math, name)
    arities = {
        "sqrt": 1, "floor": 1, "ceil": 1, "abs": 1,
        "round": (1, 2), "min": (1, 10000), "max": (1, 10000),
        "pow": 2,
    }
    if name not in arities:
        raise StandardLibraryError(f"Unknown math function '{name}'")
    expected = arities[name]
    if isinstance(expected, tuple):
        _arity(f"math.{name}", args, *expected)
    else:
        _arity(f"math.{name}", args, expected)
    for value in args:
        _number(f"math.{name}", value)
    if name == "round" and len(args) == 2 and type(args[1]) is not int:
        raise StandardLibraryError("math.round() digits must be an integer")
    if name == "pow" and type(args[0]) is int and type(args[1]) is int and args[1] > 0:
        if args[0] not in (-1, 0, 1) and args[0].bit_length() * args[1] > 4_096:
            raise StandardLibraryError("math.pow() result exceeds execution limit")
    try:
        return getattr(math, name)(*args) if name in ("sqrt", "floor", "ceil") else {
            "abs": abs, "round": round, "min": min, "max": max, "pow": pow
        }[name](*args)
    except (ValueError, OverflowError, ZeroDivisionError, TypeError):
        raise StandardLibraryError(
            f"math.{name}(): invalid operation for the supplied arguments"
        ) from None


def _string_module(name, args):
    arities = {
        "upper": 1, "lower": 1, "trim": 1, "split": (1, 2),
        "contains": 2, "starts_with": 2, "ends_with": 2,
        "replace": 3, "join": 2,
    }
    if name not in arities:
        raise StandardLibraryError(f"Unknown string function '{name}'")
    expected = arities[name]
    _arity(f"string.{name}", args, *expected) if isinstance(expected, tuple) else _arity(f"string.{name}", args, expected)
    if name == "join":
        separator, values = args
        _string("string.join", separator)
        _array("string.join", values)
        if any(type(item) is not str for item in values):
            raise StandardLibraryError("string.join() array items must be strings")
        if sum(map(len, values)) + max(0, len(values) - 1) * len(separator) > MAX_STRING_LENGTH:
            raise StandardLibraryError("string.join() result exceeds execution limit (1 MB)")
        return separator.join(values)
    _string(f"string.{name}", args[0])
    value = args[0]
    if name in ("upper", "lower", "trim"):
        result = value.upper() if name == "upper" else value.lower() if name == "lower" else value.strip()
        if len(result) > MAX_STRING_LENGTH:
            raise StandardLibraryError(f"string.{name}() result exceeds execution limit (1 MB)")
        return result
    if name == "split":
        if len(args) == 1:
            count = 0
            inside_word = False
            for character in value:
                if character.isspace():
                    inside_word = False
                elif not inside_word:
                    count += 1
                    inside_word = True
                    if count > MAX_COLLECTION_ITEMS:
                        raise StandardLibraryError("string.split() result exceeds execution limit (100,000 items)")
            return value.split()
        _string("string.split", args[1])
        if not args[1]:
            raise StandardLibraryError("string.split() separator cannot be empty")
        if value.count(args[1]) + 1 > MAX_COLLECTION_ITEMS:
            raise StandardLibraryError("string.split() result exceeds execution limit (100,000 items)")
        return value.split(args[1])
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
        raise StandardLibraryError("string.replace() search string cannot be empty")
    result_length = len(value) + value.count(old) * (len(new) - len(old))
    if result_length > MAX_STRING_LENGTH:
        raise StandardLibraryError("string.replace() result exceeds execution limit (1 MB)")
    return value.replace(old, new)


def _list(name, args):
    arities = {"len": 1, "push": 2, "pop": 1, "sort": 1, "reverse": 1,
               "contains": 2, "index_of": 2, "copy": 1}
    if name not in arities:
        raise StandardLibraryError(f"Unknown list function '{name}'")
    _arity(f"list.{name}", args, arities[name])
    values = args[0]
    _array(f"list.{name}", values)
    if name == "len": return len(values)
    if name == "push":
        if len(values) >= MAX_COLLECTION_ITEMS:
            raise StandardLibraryError("list.push() array exceeds execution limit (100,000 items)")
        values.append(args[1])
        return len(values)
    if name == "pop":
        if not values: raise StandardLibraryError("list.pop() cannot pop an empty array")
        return values.pop()
    if name == "sort":
        try: values.sort()
        except TypeError: raise StandardLibraryError("list.sort() requires comparable items") from None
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
            raise StandardLibraryError("random.randint() requires integer bounds")
        if args[0] > args[1]:
            raise StandardLibraryError("random.randint() minimum exceeds maximum")
        return random.randint(*args)
    if name == "choice":
        _arity("random.choice", args, 1)
        _array("random.choice", args[0])
        if not args[0]: raise StandardLibraryError("random.choice() requires a non-empty array")
        return random.choice(args[0])
    raise StandardLibraryError(f"Unknown random function '{name}'")


def _reject_json_constant(value):
    raise ValueError(value)


def _json(name, args):
    if name == "stringify":
        _arity("json.stringify", args, 1)
        try:
            encoder = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            chunks = []
            total_length = 0
            for chunk in encoder.iterencode(args[0]):
                total_length += len(chunk)
                if total_length > MAX_STRING_LENGTH:
                    raise StandardLibraryError("json.stringify() result exceeds execution limit (1 MB)")
                chunks.append(chunk)
            return "".join(chunks)
        except (TypeError, ValueError):
            raise StandardLibraryError("json.stringify() received an unsupported value") from None
        except RecursionError:
            raise StandardLibraryError("json.stringify() nesting exceeds execution limit") from None
    if name == "parse":
        _arity("json.parse", args, 1)
        _string("json.parse", args[0])
        try:
            result = json.loads(
                args[0],
                parse_constant=_reject_json_constant,
            )
            pending = [(result, 0)]
            while pending:
                value, depth = pending.pop()
                if depth > 100:
                    raise StandardLibraryError("json.parse() nesting depth exceeds execution limit")
                if isinstance(value, (list, dict)):
                    if len(value) > MAX_COLLECTION_ITEMS:
                        raise StandardLibraryError("json.parse() collection exceeds execution limit (100,000 items)")
                    children = value.values() if isinstance(value, dict) else value
                    pending.extend((item, depth + 1) for item in children)
                elif type(value) is str and len(value) > MAX_STRING_LENGTH:
                    raise StandardLibraryError("json.parse() string exceeds execution limit (1 MB)")
            return result
        except (json.JSONDecodeError, ValueError, RecursionError) as error:
            if isinstance(error, json.JSONDecodeError):
                detail = f"line {error.lineno}, column {error.colno}"
            else:
                detail = f"invalid constant {error}"
            raise StandardLibraryError(f"json.parse(): invalid JSON ({detail})") from None
    raise StandardLibraryError(f"Unknown json function '{name}'")


def _time(name, args):
    _arity(f"time.{name}", args, 0)
    if name == "unix": return int(time.time())
    if name == "unix_ms": return int(time.time() * 1000)
    if name == "iso": return datetime.datetime.now(datetime.timezone.utc).isoformat()
    raise StandardLibraryError(f"Unknown time function '{name}'")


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
                "collections.unique() could not compare recursively nested values"
            ) from None
        return result
    if name == "count":
        _arity("collections.count", args, 2)
        _array("collections.count", args[0])
        try:
            return args[0].count(args[1])
        except RecursionError:
            raise StandardLibraryError(
                "collections.count() could not compare recursively nested values"
            ) from None
    raise StandardLibraryError(f"Unknown collections function '{name}'")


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
}


class StandardModule:
    def __init__(self, name, input_fn=input, output=print, stringify=str, file_root=None):
        if name not in MODULES:
            raise StandardLibraryError(f"Unknown standard module '{name}'")
        self.name = name
        self.function, self.constants = MODULES[name]
        self.input_fn = input_fn
        self.output = output
        self.stringify = stringify
        self.file_root = Path(file_root or Path.cwd()).resolve()

    def get(self, name):
        if name in self.constants:
            return self.constants[name]
        raise StandardLibraryError(f"Module '{self.name}' has no member '{name}'")

    def call(self, name, arguments):
        if self.name == "io":
            return self._call_io(name, arguments)
        if self.name == "file":
            return self._call_file(name, arguments)
        if self.function is None:
            raise StandardLibraryError(f"Module '{self.name}' has no functions")
        return self.function(name, arguments)

    def _call_io(self, name, arguments):
        if name == "print":
            parts = [self.stringify(value) for value in arguments]
            if sum(map(len, parts)) + max(0, len(parts) - 1) > MAX_STRING_LENGTH:
                raise StandardLibraryError("io.print() output exceeds execution limit (1 MB)")
            self.output(" ".join(parts))
            return None
        if name in ("read_line", "read_number"):
            _arity(f"io.{name}", arguments, 0, 1)
            prompt = arguments[0] if arguments else ""
            _string(f"io.{name}", prompt)
            try:
                value = self.input_fn(prompt)
            except (EOFError, OSError):
                raise StandardLibraryError(f"io.{name}(): input is unavailable") from None
            _string(f"io.{name} input", value)
            if name == "read_line":
                return value
            try:
                number = int(value) if value.strip().lstrip("+-").isdigit() else float(value)
            except ValueError:
                raise StandardLibraryError("io.read_number(): input is not a valid number") from None
            if type(number) is float and not math.isfinite(number):
                raise StandardLibraryError("io.read_number(): number must be finite")
            return number
        raise StandardLibraryError(f"Unknown io function '{name}'")

    def _file_path(self, value):
        _string("file path", value)
        relative = Path(value)
        if relative.is_absolute() or ".." in relative.parts:
            raise StandardLibraryError("file path must stay inside the Thangix data directory")
        root = self.file_root / ".thangix_data"
        if root.is_symlink():
            raise StandardLibraryError("Thangix data directory cannot be a symbolic link")
        try:
            root.mkdir(parents=True, exist_ok=True)
            root = root.resolve()
            candidate = root
            for part in relative.parts:
                candidate = candidate / part
                if candidate.is_symlink():
                    raise StandardLibraryError(
                        "symbolic links are not allowed in file paths"
                    )
            target = candidate.resolve()
            target.relative_to(root)
        except StandardLibraryError:
            raise
        except (OSError, ValueError):
            raise StandardLibraryError("file path must stay inside the Thangix data directory") from None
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
                    raise StandardLibraryError("file.read_text(): file does not exist")
                with target.open("rb") as stream:
                    content = stream.read(1_000_001)
                if len(content) > 1_000_000:
                    raise StandardLibraryError("file.read_text(): file exceeds 1 MB limit")
                return content.decode("utf-8")
            except (OSError, UnicodeDecodeError):
                raise StandardLibraryError("file.read_text(): unable to read UTF-8 text file") from None
        if name in ("write_text", "append_text"):
            _arity(f"file.{name}", arguments, 2)
            target = self._file_path(arguments[0])
            _string(f"file.{name}", arguments[1])
            encoded_size = len(arguments[1].encode("utf-8"))
            if encoded_size > 1_000_000:
                raise StandardLibraryError(f"file.{name}(): text exceeds 1 MB limit")
            try:
                if target.exists() and not target.is_file():
                    raise StandardLibraryError(f"file.{name}(): target is not a file")
                if name == "append_text":
                    existing_size = target.stat().st_size if target.exists() else 0
                    if existing_size + encoded_size > 1_000_000:
                        raise StandardLibraryError("file.append_text(): file exceeds 1 MB limit")
                    with target.open("a", encoding="utf-8") as stream:
                        stream.write(arguments[1])
                else:
                    target.write_text(arguments[1], encoding="utf-8")
                return len(arguments[1])
            except OSError:
                raise StandardLibraryError(f"file.{name}(): unable to write file") from None
        raise StandardLibraryError(f"Unknown file function '{name}'")
