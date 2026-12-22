"""Best-effort static type inference for existing Thangix AST expressions."""

from . import parser as ast
from .typesystem import (
    BOOL,
    FLOAT,
    INT,
    NULL,
    STRING,
    UNKNOWN,
    GenericType,
    Type,
    make_union,
)


def _numeric_result(left, right, operator):
    numeric = (INT, FLOAT)
    if left not in numeric or right not in numeric:
        return UNKNOWN
    if operator == "/":
        return FLOAT
    return FLOAT if FLOAT in (left, right) else INT


def infer_expression(expression, variables=None):
    """Infer an expression type without evaluating user code.

    variables maps visible variable names to already inferred Type values.
    Unsupported or insufficiently known expressions conservatively return
    Unknown; inference never rejects or executes a program.
    """
    variables = variables or {}

    if isinstance(expression, ast.Literal):
        value = expression.value
        if type(value) is bool:
            return BOOL
        if type(value) is int:
            return INT
        if type(value) is float:
            return FLOAT
        if type(value) is str:
            return STRING
        if value is None:
            return NULL
        return UNKNOWN

    if isinstance(expression, ast.Variable):
        value = variables.get(expression.name, UNKNOWN)
        return value if isinstance(value, Type) else UNKNOWN

    if isinstance(expression, ast.ArrayLiteral):
        if not expression.elements:
            element_type = UNKNOWN
        else:
            element_type = make_union(
                *(infer_expression(item, variables) for item in expression.elements)
            )
        return GenericType("Array", (element_type,))

    if isinstance(expression, ast.DictionaryLiteral):
        if not expression.entries:
            value_type = UNKNOWN
        else:
            value_type = make_union(
                *(infer_expression(value, variables) for _, value in expression.entries)
            )
        return GenericType("Map", (STRING, value_type))

    if isinstance(expression, ast.Unary):
        operand = infer_expression(expression.right, variables)
        if expression.operator == "-" and operand in (INT, FLOAT):
            return operand
        if expression.operator == "!":
            return BOOL
        return UNKNOWN

    if isinstance(expression, ast.Binary):
        left = infer_expression(expression.left, variables)
        right = infer_expression(expression.right, variables)
        operator = expression.operator

        if operator in ("and", "or", "==", "!="):
            return BOOL
        if operator == "+" and left == STRING and right == STRING:
            return STRING
        if operator in ("+", "-", "*", "/", "%"):
            return _numeric_result(left, right, operator)
        if operator in ("<", "<=", ">", ">="):
            if left == right and left in (INT, FLOAT, STRING):
                return BOOL
            return UNKNOWN
        return UNKNOWN

    if isinstance(expression, ast.Index):
        collection = infer_expression(expression.collection, variables)
        index = infer_expression(expression.index, variables)
        if isinstance(collection, GenericType) and collection.name == "Array":
            if len(collection.arguments) == 1 and index == INT:
                return collection.arguments[0]
            return UNKNOWN
        if isinstance(collection, GenericType) and collection.name == "Map":
            if len(collection.arguments) == 2 and index == STRING:
                return collection.arguments[1]
            return UNKNOWN
        if collection == STRING:
            return STRING if index == INT else UNKNOWN
        return UNKNOWN

    if isinstance(expression, ast.Call):
        if expression.name == "print":
            return NULL
        if expression.name == "len":
            return INT
        if expression.name in ("upper", "lower", "trim", "to_string"):
            return STRING
        if expression.name == "to_number":
            return make_union(INT, FLOAT)
        if expression.name == "range":
            return GenericType("Array", (INT,))
        if expression.name == "push":
            return INT
        return UNKNOWN

    if isinstance(expression, ast.Get):
        return UNKNOWN

    if isinstance(expression, ast.MethodCall):
        return UNKNOWN

    return UNKNOWN
