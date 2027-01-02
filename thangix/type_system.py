"""Immutable type primitives and compatibility rules for Type System V1."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Type:
    """A primitive or parameterized Thangix type."""

    name: str
    arguments: tuple = ()

    def __post_init__(self):
        if type(self.name) is not str or not self.name:
            raise ValueError("Type name must be a non-empty string")
        if type(self.arguments) is not tuple or any(
            not isinstance(argument, Type) for argument in self.arguments
        ):
            raise ValueError("Type arguments must be a tuple of Type values")


INT = Type("Int")
FLOAT = Type("Float")
NUMBER = Type("Number")
STRING = Type("String")
BOOL = Type("Bool")
NULL = Type("Null")
ANY = Type("Any")
UNKNOWN = Type("Unknown")


def is_assignable(source, target):
    """Return whether a value of source type may be assigned to target type."""
    if not isinstance(source, Type) or not isinstance(target, Type):
        raise TypeError("source and target must be Type instances")

    if source == target:
        return True
    if source == ANY or target == ANY:
        return True
    if source == UNKNOWN or target == UNKNOWN:
        return False
    if source in (INT, FLOAT) and target == NUMBER:
        return True

    # Mutable collections are invariant in V1 to prevent unsafe writes.
    if source.name in ("Array", "Map") and source.name == target.name:
        return source.arguments == target.arguments
    return False


def common_type(types):
    """Return the narrowest V1 type shared by all values, or Unknown."""
    values = tuple(types)
    if not values:
        return UNKNOWN
    if any(not isinstance(value, Type) for value in values):
        raise TypeError("all values must be Type instances")
    if any(value == UNKNOWN for value in values):
        return UNKNOWN
    if all(value == values[0] for value in values):
        return values[0]
    if all(value in (INT, FLOAT, NUMBER) for value in values):
        return NUMBER
    if any(value == ANY for value in values):
        return ANY
    return UNKNOWN
