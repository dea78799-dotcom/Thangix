"""Immutable, runtime-independent type values for the Thangix type checker."""

from dataclasses import dataclass
from typing import Tuple


class Type:
    """Base class for static type descriptions."""


@dataclass(frozen=True)
class PrimitiveType(Type):
    name: str

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Primitive type name must be a non-empty string.")

    def __str__(self):
        return self.name


@dataclass(frozen=True)
class GenericType(Type):
    name: str
    arguments: Tuple[Type, ...]

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Generic type name must be a non-empty string.")
        if not isinstance(self.arguments, tuple) or not all(
            isinstance(argument, Type) for argument in self.arguments
        ):
            raise TypeError("Generic type arguments must be a tuple of Type values.")

    def __str__(self):
        return "{}<{}>".format(
            self.name, ", ".join(str(argument) for argument in self.arguments)
        )


@dataclass(frozen=True)
class FunctionType(Type):
    parameters: Tuple[Type, ...]
    returns: Type

    def __post_init__(self):
        if not isinstance(self.parameters, tuple) or not all(
            isinstance(parameter, Type) for parameter in self.parameters
        ):
            raise TypeError("Function parameters must be a tuple of Type values.")
        if not isinstance(self.returns, Type):
            raise TypeError("Function return type must be a Type value.")

    def __str__(self):
        parameters = ", ".join(str(parameter) for parameter in self.parameters)
        return "Function<({}), {}>".format(parameters, self.returns)


@dataclass(frozen=True)
class StructType(Type):
    name: str

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Struct type name must be a non-empty string.")

    def __str__(self):
        return "Struct<{}>".format(self.name)


@dataclass(frozen=True)
class UnionType(Type):
    members: Tuple[Type, ...]

    def __post_init__(self):
        if not isinstance(self.members, tuple) or not self.members:
            raise ValueError("Union type must contain at least one member.")
        if not all(isinstance(member, Type) for member in self.members):
            raise TypeError("Union members must be Type values.")

    def __str__(self):
        return " | ".join(str(member) for member in self.members)


INT = PrimitiveType("Int")
FLOAT = PrimitiveType("Float")
BOOL = PrimitiveType("Bool")
STRING = PrimitiveType("String")
NULL = PrimitiveType("Null")
ANY = PrimitiveType("Any")
UNKNOWN = PrimitiveType("Unknown")
NEVER = PrimitiveType("Never")


def make_union(*types):
    """Build a flattened, deduplicated union with deterministic member order."""
    flattened = []
    pending = list(types)
    while pending:
        value = pending.pop()
        if not isinstance(value, Type):
            raise TypeError("Union members must be Type values.")
        if value == ANY:
            return ANY
        if value == NEVER:
            continue
        if isinstance(value, UnionType):
            pending.extend(value.members)
        else:
            flattened.append(value)

    unique = {member: member for member in flattened}
    members = tuple(sorted(unique.values(), key=str))
    if not members:
        return NEVER
    if len(members) == 1:
        return members[0]
    return UnionType(members)
