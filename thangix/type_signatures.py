"""Static signatures for builtins and trusted standard-library APIs.

This table is intentionally conservative: dynamic values remain Any/Unknown,
and signatures describe the public runtime contract rather than executing code.
"""
from dataclasses import dataclass

from .types import (
    ANY, BOOL, FLOAT, INT, NULL, STRING, UNKNOWN,
    array_of, dict_of, union_of,
)


@dataclass(frozen=True, slots=True)
class Signature:
    minimum: int
    maximum: int
    parameters: tuple
    returns: object
    variadic: object | None = None


def fixed(*parameters, returns):
    return Signature(len(parameters), len(parameters), tuple(parameters), returns)


def ranged(minimum, maximum, *parameters, returns, variadic=None):
    return Signature(minimum, maximum, tuple(parameters), returns, variadic)


NUMERIC = union_of(INT, FLOAT)
ARRAY_ANY = array_of(ANY)
DICT_ANY = dict_of(ANY)
DICT_STRING_ANY = dict_of(STRING, ANY)


BUILTINS = {
    "print": ranged(0, 10000, returns=NULL, variadic=ANY),
    "len": fixed(union_of(ARRAY_ANY, STRING, DICT_ANY), returns=INT),
    "push": fixed(ARRAY_ANY, ANY, returns=INT),
    "pop": fixed(ARRAY_ANY, returns=ANY),
    "upper": fixed(STRING, returns=STRING),
    "lower": fixed(STRING, returns=STRING),
    "trim": fixed(STRING, returns=STRING),
    "to_string": fixed(ANY, returns=STRING),
    "to_number": fixed(union_of(NUMERIC, STRING), returns=NUMERIC),
    "contains": fixed(STRING, STRING, returns=BOOL),
    "starts_with": fixed(STRING, STRING, returns=BOOL),
    "ends_with": fixed(STRING, STRING, returns=BOOL),
    "replace": fixed(STRING, STRING, STRING, returns=STRING),
    "range": ranged(1, 3, INT, returns=array_of(INT), variadic=INT),
}


MODULES = {
    "math": {
        "pi": FLOAT, "e": FLOAT,
        "sqrt": fixed(NUMERIC, returns=FLOAT),
        "floor": fixed(NUMERIC, returns=INT),
        "ceil": fixed(NUMERIC, returns=INT),
        "abs": fixed(NUMERIC, returns=NUMERIC),
        "round": ranged(1, 2, NUMERIC, INT, returns=NUMERIC),
        "min": ranged(1, 10000, NUMERIC, returns=NUMERIC, variadic=NUMERIC),
        "max": ranged(1, 10000, NUMERIC, returns=NUMERIC, variadic=NUMERIC),
        "pow": fixed(NUMERIC, NUMERIC, returns=NUMERIC),
    },
    "string": {
        "upper": fixed(STRING, returns=STRING),
        "lower": fixed(STRING, returns=STRING),
        "trim": fixed(STRING, returns=STRING),
        "split": ranged(1, 2, STRING, STRING, returns=array_of(STRING)),
        "contains": fixed(STRING, STRING, returns=BOOL),
        "starts_with": fixed(STRING, STRING, returns=BOOL),
        "ends_with": fixed(STRING, STRING, returns=BOOL),
        "replace": fixed(STRING, STRING, STRING, returns=STRING),
        "join": fixed(STRING, array_of(STRING), returns=STRING),
    },
    "list": {
        "len": fixed(ARRAY_ANY, returns=INT),
        "push": fixed(ARRAY_ANY, ANY, returns=INT),
        "pop": fixed(ARRAY_ANY, returns=ANY),
        "sort": fixed(ARRAY_ANY, returns=ARRAY_ANY),
        "reverse": fixed(ARRAY_ANY, returns=ARRAY_ANY),
        "contains": fixed(ARRAY_ANY, ANY, returns=BOOL),
        "index_of": fixed(ARRAY_ANY, ANY, returns=INT),
        "copy": fixed(ARRAY_ANY, returns=ARRAY_ANY),
    },
    "random": {
        "randint": fixed(INT, INT, returns=INT),
        "choice": fixed(ARRAY_ANY, returns=ANY),
    },
    "json": {
        "stringify": fixed(ANY, returns=STRING),
        "parse": fixed(STRING, returns=ANY),
    },
    "time": {
        "unix": fixed(returns=INT),
        "unix_ms": fixed(returns=INT),
        "iso": fixed(returns=STRING),
    },
    "collections": {
        "unique": fixed(ARRAY_ANY, returns=ARRAY_ANY),
        "count": fixed(ARRAY_ANY, ANY, returns=INT),
    },
    "language": {
        "detect": fixed(STRING, returns=DICT_STRING_ANY),
        "translate": fixed(STRING, STRING, returns=DICT_STRING_ANY),
        "country": fixed(returns=DICT_STRING_ANY),
        "locale": fixed(returns=DICT_STRING_ANY),
        "timezone": fixed(returns=DICT_STRING_ANY),
        "normalize": ranged(1, 2, STRING, STRING, returns=STRING),
        "languages": fixed(returns=array_of(DICT_STRING_ANY)),
    },
    "io": {
        "print": ranged(0, 10000, returns=NULL, variadic=ANY),
        "read_line": ranged(0, 1, STRING, returns=STRING),
        "read_number": ranged(0, 1, STRING, returns=NUMERIC),
    },
    "file": {
        "exists": fixed(STRING, returns=BOOL),
        "read_text": fixed(STRING, returns=STRING),
        "write_text": fixed(STRING, STRING, returns=INT),
        "append_text": fixed(STRING, STRING, returns=INT),
    },
    "system": {
        "name": STRING, "version": STRING, "implementation": STRING,
    },
}
