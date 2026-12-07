import datetime
import json
import math
import platform
import random
import time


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


def _array(name, value):
    if type(value) is not list:
        raise StandardLibraryError(f"{name}() requires an array")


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
    try:
        return getattr(math, name)(*args) if name in ("sqrt", "floor", "ceil") else {
            "abs": abs, "round": round, "min": min, "max": max, "pow": pow
        }[name](*args)
    except (ValueError, OverflowError) as error:
        raise StandardLibraryError(f"math.{name}(): {error}") from None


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
        return separator.join(values)
    _string(f"string.{name}", args[0])
    value = args[0]
    if name == "upper": return value.upper()
    if name == "lower": return value.lower()
    if name == "trim": return value.strip()
    if name == "split":
        if len(args) == 1: return value.split()
        _string("string.split", args[1])
        if not args[1]:
            raise StandardLibraryError("string.split() separator cannot be empty")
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
        try: return json.dumps(args[0], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError): raise StandardLibraryError("json.stringify() received an unsupported value") from None
    if name == "parse":
        _arity("json.parse", args, 1)
        _string("json.parse", args[0])
        try:
            return json.loads(
                args[0],
                parse_constant=_reject_json_constant,
            )
        except (json.JSONDecodeError, ValueError) as error:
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
        for item in args[0]:
            if item not in result: result.append(item)
        return result
    if name == "count":
        _arity("collections.count", args, 2)
        _array("collections.count", args[0])
        return args[0].count(args[1])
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
}


class StandardModule:
    def __init__(self, name):
        if name not in MODULES:
            raise StandardLibraryError(f"Unknown standard module '{name}'")
        self.name = name
        self.function, self.constants = MODULES[name]

    def get(self, name):
        if name in self.constants:
            return self.constants[name]
        raise StandardLibraryError(f"Module '{self.name}' has no member '{name}'")

    def call(self, name, arguments):
        if self.function is None:
            raise StandardLibraryError(f"Module '{self.name}' has no functions")
        return self.function(name, arguments)
