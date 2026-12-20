from dataclasses import dataclass


MAX_UNION_MEMBERS = 64
MAX_TYPE_DEPTH = 128


@dataclass(frozen=True, slots=True)
class Type:
    kind: str
    name: str | None = None
    arguments: tuple["Type", ...] = ()
    parameters: tuple["Type", ...] = ()
    return_type: "Type | None" = None
    fields: tuple[tuple[str, "Type"], ...] | None = None

    def __post_init__(self):
        _validate_type_shape(self)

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


def _validate_type_shape(value, depth=0):
    if depth > MAX_TYPE_DEPTH:
        raise ValueError(f"type nesting exceeds {MAX_TYPE_DEPTH} levels")
    if not isinstance(value, Type):
        raise TypeError("expected a Thangix Type")
    if not isinstance(value.kind, str):
        raise TypeError("type kind must be a string")

    primitive = {"Null", "Bool", "Int", "Float", "String", "Any", "Unknown"}
    if value.kind in primitive:
        valid = (
            value.name is None and value.arguments == ()
            and value.parameters == () and value.return_type is None
            and value.fields is None
        )
    elif value.kind == "Array":
        valid = (
            value.name is None and isinstance(value.arguments, tuple)
            and len(value.arguments) == 1 and value.parameters == ()
            and value.return_type is None and value.fields is None
        )
        if valid:
            _validate_type_shape(value.arguments[0], depth + 1)
    elif value.kind == "Dict":
        valid = (
            value.name is None and isinstance(value.arguments, tuple)
            and len(value.arguments) == 2 and value.parameters == ()
            and value.return_type is None
            and (value.fields is None or isinstance(value.fields, tuple))
        )
        if valid:
            _validate_type_shape(value.arguments[0], depth + 1)
            _validate_type_shape(value.arguments[1], depth + 1)
            valid = value.arguments[0].kind == "String"
        if valid and value.fields is not None:
            seen = set()
            for item in value.fields:
                if not isinstance(item, tuple) or len(item) != 2:
                    valid = False
                    break
                key, field_type = item
                if not isinstance(key, str) or key in seen:
                    valid = False
                    break
                seen.add(key)
                _validate_type_shape(field_type, depth + 1)
    elif value.kind in ("Struct", "Module"):
        valid = (
            isinstance(value.name, str) and bool(value.name)
            and value.arguments == () and value.parameters == ()
            and value.return_type is None and value.fields is None
        )
    elif value.kind == "Function":
        valid = (
            value.name is None and value.arguments == ()
            and isinstance(value.parameters, tuple)
            and isinstance(value.return_type, Type) and value.fields is None
        )
        if valid:
            for parameter in value.parameters:
                _validate_type_shape(parameter, depth + 1)
            _validate_type_shape(value.return_type, depth + 1)
    elif value.kind == "Union":
        valid = (
            value.name is None and isinstance(value.arguments, tuple)
            and 2 <= len(value.arguments) <= MAX_UNION_MEMBERS
            and value.parameters == () and value.return_type is None
            and value.fields is None
        )
        if valid:
            for member in value.arguments:
                _validate_type_shape(member, depth + 1)
                if member.kind in ("Union", "Any", "Unknown"):
                    valid = False
            valid = valid and len(set(value.arguments)) == len(value.arguments)
    else:
        valid = (
            bool(value.kind) and value.name is None
            and value.arguments == () and value.parameters == ()
            and value.return_type is None and value.fields is None
        )

    if not valid:
        raise ValueError(f"invalid shape for Thangix type '{value.kind}'")


NULL = Type("Null")
BOOL = Type("Bool")
INT = Type("Int")
FLOAT = Type("Float")
STRING = Type("String")
ANY = Type("Any")
UNKNOWN = Type("Unknown")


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
