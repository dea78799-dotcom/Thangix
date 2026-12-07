"""Fixed-width numeric semantics for Thangix v0.8."""
from dataclasses import dataclass
import math
import struct


INTEGER_RANGES = {
    "i32": (-(2 ** 31), 2 ** 31 - 1),
    "i64": (-(2 ** 63), 2 ** 63 - 1),
}
FLOAT_MAX = {
    "f32": 3.4028234663852886e38,
    "f64": float.fromhex("0x1.fffffffffffffp+1023"),
}


class NumericError(ValueError):
    pass


@dataclass(frozen=True)
class NumericValue:
    kind: str
    value: object


def unwrap(value):
    return value.value if isinstance(value, NumericValue) else value


def make_numeric(kind, value):
    value = unwrap(value)
    if kind in INTEGER_RANGES:
        if type(value) is bool or not isinstance(value, (int, float)):
            raise NumericError(f"{kind} conversion requires a number")
        if isinstance(value, float):
            if not math.isfinite(value) or not value.is_integer():
                raise NumericError(f"{kind} conversion requires a finite whole number")
            value = int(value)
        low, high = INTEGER_RANGES[kind]
        if not low <= value <= high:
            raise NumericError(f"{kind} overflow: value outside [{low}, {high}]")
        return NumericValue(kind, int(value))
    if kind in FLOAT_MAX:
        if type(value) is bool or not isinstance(value, (int, float)):
            raise NumericError(f"{kind} conversion requires a number")
        value = float(value)
        if not math.isfinite(value) or abs(value) > FLOAT_MAX[kind]:
            raise NumericError(f"{kind} overflow: value is not finite or is out of range")
        if kind == "f32":
            try:
                value = struct.unpack("!f", struct.pack("!f", value))[0]
            except OverflowError:
                raise NumericError("f32 overflow") from None
        if not math.isfinite(value):
            raise NumericError(f"{kind} overflow")
        return NumericValue(kind, value)
    raise NumericError(f"Unknown numeric type '{kind}'")


def numeric_binary(operator, left, right):
    if not isinstance(left, NumericValue) or not isinstance(right, NumericValue):
        raise NumericError("Numeric operator requires numeric values")
    if left.kind != right.kind:
        raise NumericError("Numeric operands must have the same type")
    kind, a, b = left.kind, left.value, right.value
    if operator == "+":
        result = a + b
    elif operator == "-":
        result = a - b
    elif operator == "*":
        result = a * b
    elif operator == "/":
        if b == 0:
            raise NumericError("Division by zero")
        if kind in INTEGER_RANGES:
            result = abs(a) // abs(b)
            if (a < 0) != (b < 0):
                result = -result
        else:
            result = a / b
    elif operator == "%":
        if b == 0:
            raise NumericError("Modulo by zero")
        if kind in INTEGER_RANGES:
            quotient = abs(a) // abs(b)
            if (a < 0) != (b < 0):
                quotient = -quotient
            result = a - quotient * b
        else:
            result = math.fmod(a, b)
    else:
        raise NumericError(f"Unsupported numeric operator '{operator}'")
    return make_numeric(kind, result)
