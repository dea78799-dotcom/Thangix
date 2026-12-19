from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Type:
    kind: str
    name: str | None = None
    arguments: tuple["Type", ...] = ()
    parameters: tuple["Type", ...] = ()
    return_type: "Type | None" = None
    fields: tuple[tuple[str, "Type"], ...] | None = None

    def __str__(self):
        if self.kind == "Array":
            return f"Array<{self.arguments[0]}>"
        if self.kind == "Dict":
            return f"Dict<{self.arguments[0]}, {self.arguments[1]}>"
        if self.kind == "Struct":
            return f"Struct<{self.name}>"
        if self.kind == "Module":
            return f"Module<{self.name}>"
        if self.kind == "Function":
            parameters = ", ".join(map(str, self.parameters))
            return f"Function<({parameters}) -> {self.return_type}>"
        if self.kind == "Union":
            return "Union<" + ", ".join(map(str, self.arguments)) + ">"
        return self.kind


NULL = Type("Null")
BOOL = Type("Bool")
INT = Type("Int")
FLOAT = Type("Float")
STRING = Type("String")
ANY = Type("Any")
UNKNOWN = Type("Unknown")
MAX_UNION_MEMBERS = 64


def array_of(element_type):
    _require_type(element_type)
    return Type("Array", arguments=(element_type,))


def dict_of(value_type, key_type=STRING):
    _require_type(key_type)
    _require_type(value_type)
    if key_type != STRING:
        raise ValueError("Thangix dictionary keys must have String type")
    return Type("Dict", arguments=(key_type, value_type))


def record_of(fields):
    if not isinstance(fields, (dict, tuple, list)):
        raise TypeError("record fields must be a mapping or sequence")
    items = tuple(fields.items()) if isinstance(fields, dict) else tuple(fields)
    normalized = []
    seen = set()
    for key, value_type in items:
        if not isinstance(key, str):
            raise TypeError("record field names must be strings")
        _require_type(value_type)
        if key in seen:
            raise ValueError("record field names must be unique")
        seen.add(key)
        normalized.append((key, value_type))
    return Type("Dict", arguments=(STRING, union_of(*(value for _, value in normalized))), fields=tuple(normalized))


def struct_type(name):
    _require_name(name)
    return Type("Struct", name=name)


def module_type(name):
    _require_name(name)
    return Type("Module", name=name)


def function_type(parameters, return_type):
    parameters = tuple(parameters)
    for parameter in parameters:
        _require_type(parameter)
    _require_type(return_type)
    return Type("Function", parameters=parameters, return_type=return_type)


def union_of(*types):
    flattened = set()
    has_unknown = False
    overflow = False
    for value in types:
        _require_type(value)
        if value == ANY:
            return ANY
        if value == UNKNOWN:
            has_unknown = True
            continue
        members = value.arguments if value.kind == "Union" else (value,)
        for member in members:
            if member == ANY:
                return ANY
            if member == UNKNOWN:
                has_unknown = True
                continue
            flattened.add(member)
            if len(flattened) > MAX_UNION_MEMBERS:
                overflow = True
                flattened.clear()
    if has_unknown:
        return UNKNOWN
    if overflow:
        return ANY
    if not flattened:
        return UNKNOWN
    if len(flattened) == 1:
        return next(iter(flattened))
    ordered = tuple(sorted(flattened, key=_sort_key))
    return Type("Union", arguments=ordered)

def literal_type(value):
    if value is None:
        return NULL
    if type(value) is bool:
        return BOOL
    if type(value) is int:
        return INT
    if type(value) is float:
        return FLOAT
    if type(value) is str:
        return STRING
    return ANY


def is_numeric(value):
    _require_type(value)
    if value in (INT, FLOAT):
        return True
    if value.kind == "Union":
        return all(is_numeric(member) for member in value.arguments)
    return False


def _sort_key(value):
    return (value.kind, value.name or "", str(value))


def _require_type(value):
    if not isinstance(value, Type):
        raise TypeError("expected a Thangix Type")


def _require_name(name):
    if not isinstance(name, str) or not name:
        raise ValueError("type name must be a non-empty string")
