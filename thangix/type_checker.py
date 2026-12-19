from . import parser as ast
from .diagnostics import DiagnosticError
from .types import (
    ANY, BOOL, FLOAT, INT, STRING, UNKNOWN,
    array_of, dict_of, literal_type, module_type, struct_type, union_of,
)


class TypeAnalysisError(DiagnosticError):
    default_category = "type"


class TypeScope:
    def __init__(self, parent=None):
        self.parent = parent
        self.values = {}

    def define(self, name, value):
        self.values[name] = value

    def get(self, name):
        scope = self
        while scope is not None:
            if name in scope.values:
                return scope.values[name]
            scope = scope.parent
        return UNKNOWN

    def assign(self, name, value):
        scope = self
        while scope is not None:
            if name in scope.values:
                previous = scope.values[name]
                scope.values[name] = previous if previous == value else ANY
                return

    def widen_collection(self, name, value_type):
        scope = self
        while scope is not None:
            if name in scope.values:
                previous = scope.values[name]
                if previous.kind == "Array":
                    scope.values[name] = array_of(union_of(previous.arguments[0], value_type))
                elif previous.kind == "Dict":
                    scope.values[name] = dict_of(union_of(previous.arguments[1], value_type))
                else:
                    scope.values[name] = ANY
                return
            scope = scope.parent


class TypeChecker:
    """Conservative expression inference; this pass never evaluates Thangix code."""

    def __init__(self):
        self.scope = TypeScope()
        self.location = None
        self.pending_functions = []

    def analyze(self, program):
        if not isinstance(program, ast.Block):
            self._fail(
                "Type analysis requires a program block",
                "E5199",
                "Pass the parsed program block to type analysis.",
            )
        self._block(program, create_scope=False)
        return program

    def _fail(self, message, code, hint):
        line, column = self.location or (None, None)
        raise TypeAnalysisError(message, line, column, code=code, hint=hint)

    def _block(self, block, *, create_scope=True):
        previous = self.scope
        pending = []
        self.pending_functions.append(pending)
        if create_scope:
            self.scope = TypeScope(previous)
        try:
            for statement in block.statements:
                self._statement(statement)
            for declaration, method, location in pending:
                previous_location = self.location
                self.location = location
                try:
                    self._function(declaration, method=method)
                finally:
                    self.location = previous_location
        finally:
            self.pending_functions.pop()
            self.scope = previous

    def _function(self, declaration, *, method=False):
        previous = self.scope
        self.scope = TypeScope(previous)
        if method:
            self.scope.define("self", ANY)
        for parameter in declaration.parameters:
            self.scope.define(parameter, UNKNOWN)
        try:
            self._block(declaration.body, create_scope=False)
        finally:
            self.scope = previous

    def _statement(self, node):
        if isinstance(node, ast.Located):
            previous = self.location
            self.location = (node.line, node.column)
            try:
                self._statement(node.statement)
            finally:
                self.location = previous
            return

        if isinstance(node, ast.Block):
            self._block(node)
        elif isinstance(node, ast.Import):
            self.scope.define(node.name, module_type(node.name))
        elif isinstance(node, ast.Let):
            self.scope.define(node.name, self._expression(node.initializer))
        elif isinstance(node, ast.Assign):
            value_type = self._expression(node.value)
            self.scope.assign(node.name, value_type)
        elif isinstance(node, ast.Function):
            self.scope.define(node.name, UNKNOWN)
            self.pending_functions[-1].append((node, False, self.location))
        elif isinstance(node, ast.Struct):
            self.scope.define(node.name, struct_type(node.name))
            for method in node.methods:
                self.pending_functions[-1].append((method, True, self.location))
        elif isinstance(node, ast.Return):
            if node.value is not None:
                self._expression(node.value)
        elif isinstance(node, ast.Throw):
            self._expression(node.value)
        elif isinstance(node, ast.ExpressionStatement):
            self._expression(node.expression)
        elif isinstance(node, ast.If):
            self._expression(node.condition)
            self._block(node.then_branch)
            if node.else_branch is not None:
                self._block(node.else_branch)
        elif isinstance(node, ast.While):
            self._expression(node.condition)
            self._block(node.body)
        elif isinstance(node, ast.For):
            iterable_type = self._expression(node.iterable)
            item_type = self._iterable_item_type(iterable_type)
            previous = self.scope
            self.scope = TypeScope(previous)
            self.scope.define(node.name, item_type)
            try:
                self._block(node.body, create_scope=False)
            finally:
                self.scope = previous
        elif isinstance(node, ast.TryCatch):
            self._block(node.try_branch)
            previous = self.scope
            self.scope = TypeScope(previous)
            self.scope.define(node.catch_name, ANY)
            try:
                self._block(node.catch_branch, create_scope=False)
            finally:
                self.scope = previous
        elif isinstance(node, ast.Set):
            self._expression(node.object)
            self._expression(node.value)
        elif isinstance(node, ast.IndexAssign):
            collection_type = self._expression(node.collection)
            index_type = self._expression(node.index)
            value_type = self._expression(node.value)
            self._check_index(collection_type, index_type)
            if isinstance(node.collection, ast.Variable):
                self.scope.widen_collection(node.collection.name, value_type)
            elif isinstance(node.collection, ast.Index):
                self._widen_nested_collection(node.collection)
        elif isinstance(node, (ast.Break, ast.Continue)):
            return
        else:
            self._fail(
                f"Unsupported statement in type analysis: {type(node).__name__}",
                "E5199",
                "Update the type checker when a new statement type is added.",
            )

    def _widen_nested_collection(self, node):
        if isinstance(node.collection, ast.Variable):
            self.scope.assign(node.collection.name, ANY)
        elif isinstance(node.collection, ast.Index):
            self._widen_nested_collection(node.collection)

    def _iterable_item_type(self, value_type):
        if value_type in (ANY, UNKNOWN):
            return UNKNOWN
        members = value_type.arguments if value_type.kind == "Union" else (value_type,)
        results = []
        for member in members:
            if member.kind == "Array":
                results.append(member.arguments[0])
            elif member == STRING:
                results.append(STRING)
            elif member.kind == "Dict":
                results.append(member.arguments[0])
            else:
                return ANY
        return union_of(*results)

    def _expression(self, node):
        if isinstance(node, ast.Literal):
            return literal_type(node.value)
        if isinstance(node, ast.Variable):
            return self.scope.get(node.name)
        if isinstance(node, ast.ArrayLiteral):
            return array_of(union_of(*(self._expression(item) for item in node.elements)))
        if isinstance(node, ast.DictionaryLiteral):
            return dict_of(union_of(*(self._expression(value) for _, value in node.entries)))
        if isinstance(node, ast.Unary):
            operand = self._expression(node.right)
            if node.operator == "!":
                return BOOL
            if not self._is_dynamic(operand) and not self._all_members(operand, self._is_numeric):
                self._fail(
                    f"Unary '-' does not support operand type {operand}",
                    "E5101",
                    "Use a numeric value (Int or Float) with unary '-'.",
                )
            return operand
        if isinstance(node, ast.Binary):
            left = self._expression(node.left)
            right = self._expression(node.right)
            return self._binary_type(left, node.operator, right)
        if isinstance(node, ast.Index):
            collection_type = self._expression(node.collection)
            index_type = self._expression(node.index)
            return self._check_index(collection_type, index_type)
        if isinstance(node, ast.Call):
            for argument in node.arguments:
                self._expression(argument)
            return UNKNOWN
        if isinstance(node, ast.Get):
            self._expression(node.object)
            return UNKNOWN
        if isinstance(node, ast.MethodCall):
            self._expression(node.object)
            for argument in node.arguments:
                self._expression(argument)
            return UNKNOWN
        self._fail(
            f"Unsupported expression in type analysis: {type(node).__name__}",
            "E5199",
            "Update the type checker when a new expression type is added.",
        )

    @staticmethod
    def _is_dynamic(value_type):
        return value_type in (ANY, UNKNOWN)

    @staticmethod
    def _is_numeric(value_type):
        return value_type in (INT, FLOAT)

    @staticmethod
    def _members(value_type):
        return value_type.arguments if value_type.kind == "Union" else (value_type,)

    def _all_members(self, value_type, predicate):
        return all(predicate(member) for member in self._members(value_type))

    def _binary_type(self, left, operator, right):
        if operator in ("and", "or", "==", "!="):
            return BOOL
        if self._is_dynamic(left) or self._is_dynamic(right):
            return UNKNOWN
        left_members = self._members(left)
        right_members = self._members(right)
        if operator == "+":
            results = []
            for first in left_members:
                for second in right_members:
                    if first == STRING and second == STRING:
                        results.append(STRING)
                    elif self._is_numeric(first) and self._is_numeric(second):
                        results.append(FLOAT if FLOAT in (first, second) else INT)
                    else:
                        self._operator_error(operator, left, right)
            return union_of(*results)
        if operator in ("-", "*", "/", "%"):
            if not self._all_members(left, self._is_numeric) or not self._all_members(right, self._is_numeric):
                self._operator_error(operator, left, right)
            if operator == "/":
                return FLOAT
            results = [
                FLOAT if FLOAT in (first, second) else INT
                for first in left_members for second in right_members
            ]
            return union_of(*results)
        if operator in ("<", "<=", ">", ">="):
            if any(
                first != second or first not in (INT, FLOAT, STRING)
                for first in left_members for second in right_members
            ):
                self._operator_error(operator, left, right)
            return BOOL
        self._fail(
            f"Unsupported binary operator '{operator}' in type analysis",
            "E5199",
            "Update the type checker when a new binary operator is added.",
        )

    def _operator_error(self, operator, left, right):
        self._fail(
            f"Operator '{operator}' does not support operand types {left} and {right}",
            "E5101",
            "Use compatible numeric operands, or two strings with '+'.",
        )

    def _check_index(self, collection_type, index_type):
        if self._is_dynamic(collection_type) or self._is_dynamic(index_type):
            return UNKNOWN
        index_members = self._members(index_type)
        results = []
        for member in self._members(collection_type):
            if member.kind == "Array" or member == STRING:
                if any(index != INT for index in index_members):
                    self._fail(
                        f"Index must be Int, got {index_type}",
                        "E5102",
                        "Use an integer index for arrays and strings.",
                    )
                results.append(member.arguments[0] if member.kind == "Array" else STRING)
            elif member.kind == "Dict":
                if any(index != STRING for index in index_members):
                    self._fail(
                        f"Dictionary key must be String, got {index_type}",
                        "E5102",
                        "Use a string key when indexing a dictionary.",
                    )
                results.append(member.arguments[1])
            else:
                self._fail(
                    f"Cannot index value of type {member}",
                    "E5102",
                    "Index an Array, String, or Dict value.",
                )
        return union_of(*results)


def analyze_types(program):
    return TypeChecker().analyze(program)


def infer_expression(expression, *, scope=None):
    checker = TypeChecker()
    if scope:
        for name, value_type in scope.items():
            checker.scope.define(name, value_type)
    return checker._expression(expression)
