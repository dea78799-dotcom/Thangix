"""Isolated runtime execution for Thangix v0.8 module graphs."""
from dataclasses import dataclass

from . import ast
from .numeric import NumericError, NumericValue, make_numeric, numeric_binary, unwrap


class ModuleRuntimeError(Exception):
    """Raised when a v0.8 module fails during runtime execution."""


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


@dataclass
class RecordValue:
    declaration: ast.RecordDecl
    fields: dict


class Environment:
    def __init__(self, enclosing=None):
        self.values = {}
        self.constants = set()
        self.enclosing = enclosing

    def define(self, name, value, constant=False):
        self.values[name] = value
        if constant:
            self.constants.add(name)

    def get(self, name):
        if name in self.values:
            return self.values[name]
        if self.enclosing is not None:
            return self.enclosing.get(name)
        raise ModuleRuntimeError(f"Unknown runtime name '{name}'")

    def assign(self, name, value):
        if name in self.values:
            if name in self.constants:
                raise ModuleRuntimeError(f"Cannot assign to constant '{name}'")
            self.values[name] = value
            return
        if self.enclosing is not None:
            self.enclosing.assign(name, value)
            return
        raise ModuleRuntimeError(f"Unknown runtime variable '{name}'")


@dataclass
class RuntimeFunction:
    declaration: ast.FunctionDecl
    closure: Environment
    module_path: str


class ModuleRuntime:
    """Executes a checked ModuleGraph with one environment per source module."""

    def __init__(self, graph, output=print, max_steps=100000):
        self.graph = graph
        self.output = output
        self.max_steps = max_steps
        self.steps = 0
        self.environments = {}
        self._active_path = None

    def run(self):
        self.graph.check_types()
        for unit in self.graph.dependency_order:
            self._initialize_module(unit)
        entries = [
            declaration
            for declaration in self.graph.entry.program.declarations
            if isinstance(declaration, ast.FunctionDecl) and declaration.entry
        ]
        if len(entries) != 1:
            raise ModuleRuntimeError(
                f"{self.graph.entry.path}: executable module graph requires exactly one entry function"
            )
        function = self.environments[self.graph.entry.path].get(entries[0].name)
        return self._call(function, [])

    def _initialize_module(self, unit):
        environment = Environment()
        self.environments[unit.path] = environment
        for import_decl in unit.program.imports:
            dependency = unit.dependency_by_import[import_decl.path]
            dependency_environment = self.environments.get(dependency.path)
            if dependency_environment is None:
                raise ModuleRuntimeError(
                    f"{unit.path}: dependency '{import_decl.path}' was not initialized first"
                )
            for name in import_decl.names:
                environment.define(name, dependency_environment.get(name), constant=True)

        for declaration in unit.program.declarations:
            if isinstance(declaration, ast.FunctionDecl):
                environment.define(
                    declaration.name,
                    RuntimeFunction(declaration, environment, str(unit.path)),
                )
            elif isinstance(declaration, ast.RecordDecl):
                environment.define(declaration.name, declaration, constant=True)

    def _tick(self):
        self.steps += 1
        if self.steps > self.max_steps:
            raise ModuleRuntimeError("Execution step limit exceeded")

    def _call(self, function, arguments):
        if not isinstance(function, RuntimeFunction):
            raise ModuleRuntimeError("Attempted to call a non-function value")
        declaration = function.declaration
        if len(arguments) != len(declaration.parameters):
            raise ModuleRuntimeError(
                f"Function '{declaration.name}' expects {len(declaration.parameters)} "
                f"argument(s), got {len(arguments)}"
            )
        local = Environment(function.closure)
        for parameter, value in zip(declaration.parameters, arguments):
            local.define(parameter.name, value, constant=True)
        previous_path = self._active_path
        self._active_path = function.module_path
        try:
            try:
                self._execute_block(declaration.body, local, new_scope=False)
            except _Return as signal:
                return signal.value
            except ModuleRuntimeError as exc:
                prefix = f"{function.module_path}: "
                if str(exc).startswith(prefix):
                    raise
                raise ModuleRuntimeError(prefix + str(exc)) from exc
            return None
        finally:
            self._active_path = previous_path

    def _execute_block(self, block, parent, new_scope=True):
        environment = Environment(parent) if new_scope else parent
        for statement in block.statements:
            self._execute_statement(statement, environment)

    def _execute_statement(self, statement, environment):
        self._tick()
        if isinstance(statement, ast.VarDecl):
            value = self._evaluate(statement.initializer, environment)
            environment.define(statement.name, value, statement.constant)
            return
        if isinstance(statement, ast.Assign):
            value = self._evaluate(statement.value, environment)
            target = statement.target
            if isinstance(target, ast.Name):
                environment.assign(target.value, value)
            elif isinstance(target, ast.Member):
                instance = self._evaluate(target.object, environment)
                if not isinstance(instance, RecordValue) or target.name not in instance.fields:
                    raise ModuleRuntimeError(f"Unknown record field '{target.name}'")
                instance.fields[target.name] = value
            elif isinstance(target, ast.Index):
                collection = self._evaluate(target.object, environment)
                index = unwrap(self._evaluate(target.index, environment))
                if not isinstance(collection, list) or type(index) is not int:
                    raise ModuleRuntimeError("Indexed assignment requires an array and integer index")
                try:
                    collection[index] = value
                except IndexError:
                    raise ModuleRuntimeError("Array index out of range") from None
            else:
                raise ModuleRuntimeError("Invalid assignment target")
            return
        if isinstance(statement, ast.IfStmt):
            if self._evaluate(statement.condition, environment):
                self._execute_block(statement.then_branch, environment)
            elif statement.else_branch is not None:
                self._execute_block(statement.else_branch, environment)
            return
        if isinstance(statement, ast.WhileStmt):
            while self._evaluate(statement.condition, environment):
                self._tick()
                try:
                    self._execute_block(statement.body, environment)
                except _Continue:
                    continue
                except _Break:
                    break
            return
        if isinstance(statement, ast.ForStmt):
            values = self._evaluate(statement.iterable, environment)
            if not isinstance(values, (list, str)):
                raise ModuleRuntimeError("for loop requires an array or text")
            for value in values:
                self._tick()
                loop_environment = Environment(environment)
                loop_environment.define(statement.name, value, constant=True)
                try:
                    self._execute_block(statement.body, loop_environment)
                except _Continue:
                    continue
                except _Break:
                    break
            return
        if isinstance(statement, ast.ReturnStmt):
            value = None if statement.value is None else self._evaluate(statement.value, environment)
            raise _Return(value)
        if isinstance(statement, ast.BreakStmt):
            raise _Break()
        if isinstance(statement, ast.ContinueStmt):
            raise _Continue()
        if isinstance(statement, ast.ExprStmt):
            self._evaluate(statement.expression, environment)
            return
        raise ModuleRuntimeError(f"Unsupported statement '{type(statement).__name__}'")

    def _evaluate(self, expression, environment):
        self._tick()
        if isinstance(expression, ast.Literal):
            value = expression.value
            if type(value) is int:
                return make_numeric("i32", value)
            if type(value) is float:
                return make_numeric("f64", value)
            return value
        if isinstance(expression, ast.Name):
            return environment.get(expression.value)
        if isinstance(expression, ast.ArrayLiteral):
            return [self._evaluate(item, environment) for item in expression.elements]
        if isinstance(expression, ast.Unary):
            if (
                expression.operator == "-"
                and isinstance(expression.operand, ast.Literal)
                and type(expression.operand.value) is int
                and expression.operand.value == 2 ** 31
            ):
                return make_numeric("i32", -(2 ** 31))
            value = self._evaluate(expression.operand, environment)
            if expression.operator == "-":
                if isinstance(value, NumericValue):
                    return make_numeric(value.kind, -value.value)
                raise ModuleRuntimeError("Unary '-' requires a numeric value")
            if expression.operator in ("!", "not"):
                return not value
        if isinstance(expression, ast.Binary):
            left = self._evaluate(expression.left, environment)
            operator = expression.operator
            if operator == "and":
                return bool(left) and bool(self._evaluate(expression.right, environment))
            if operator == "or":
                return bool(left) or bool(self._evaluate(expression.right, environment))
            right = self._evaluate(expression.right, environment)
            if operator in {"+", "-", "*", "/", "%"}:
                if isinstance(left, NumericValue) and isinstance(right, NumericValue):
                    try:
                        return numeric_binary(operator, left, right)
                    except NumericError as exc:
                        raise ModuleRuntimeError(str(exc)) from exc
                if operator == "+" and isinstance(left, str) and isinstance(right, str):
                    return left + right
                raise ModuleRuntimeError("Arithmetic operands must have matching numeric types")
            left_value, right_value = unwrap(left), unwrap(right)
            if operator == "==":
                return type(left) is type(right) and left_value == right_value
            if operator == "!=":
                return type(left) is not type(right) or left_value != right_value
            if operator == "<":
                return left_value < right_value
            if operator == "<=":
                return left_value <= right_value
            if operator == ">":
                return left_value > right_value
            if operator == ">=":
                return left_value >= right_value
        if isinstance(expression, ast.Member):
            instance = self._evaluate(expression.object, environment)
            if not isinstance(instance, RecordValue) or expression.name not in instance.fields:
                raise ModuleRuntimeError(f"Unknown record field '{expression.name}'")
            return instance.fields[expression.name]
        if isinstance(expression, ast.Index):
            collection = self._evaluate(expression.object, environment)
            index = self._evaluate(expression.index, environment)
            index = unwrap(index)
            if not isinstance(collection, (list, str)) or type(index) is not int:
                raise ModuleRuntimeError("Indexing requires an array or text and an integer index")
            try:
                return collection[index]
            except IndexError:
                raise ModuleRuntimeError("Index out of range") from None
        if isinstance(expression, ast.Call):
            if not isinstance(expression.callee, ast.Name):
                raise ModuleRuntimeError("Only named calls are supported")
            name = expression.callee.value
            arguments = [self._evaluate(item, environment) for item in expression.arguments]
            if name in {"i32", "i64", "f32", "f64"}:
                if len(arguments) != 1:
                    raise ModuleRuntimeError(f"{name}() expects exactly one argument")
                try:
                    return make_numeric(name, arguments[0])
                except NumericError as exc:
                    raise ModuleRuntimeError(str(exc)) from exc
            if name == "output":
                self.output(" ".join(self._stringify(value) for value in arguments))
                return None
            if name == "range":
                arguments = [unwrap(value) for value in arguments]
                if not 1 <= len(arguments) <= 3 or any(type(value) is not int for value in arguments):
                    raise ModuleRuntimeError("range() expects 1 to 3 integer arguments")
                if len(arguments) == 1:
                    start, stop, step = 0, arguments[0], 1
                elif len(arguments) == 2:
                    start, stop = arguments
                    step = 1
                else:
                    start, stop, step = arguments
                if step == 0:
                    raise ModuleRuntimeError("range() step cannot be zero")
                if len(range(start, stop, step)) > self.max_steps:
                    raise ModuleRuntimeError("range() result exceeds execution limit")
                return [make_numeric("i32", value) for value in range(start, stop, step)]
            value = environment.get(name)
            if isinstance(value, ast.RecordDecl):
                if arguments:
                    raise ModuleRuntimeError(f"Record constructor '{name}' expects no arguments")
                return RecordValue(value, {field.name: None for field in value.fields})
            return self._call(value, arguments)
        raise ModuleRuntimeError(f"Unsupported expression '{type(expression).__name__}'")

    @staticmethod
    def _stringify(value):
        if isinstance(value, NumericValue):
            return str(value.value)
        if value is True:
            return "true"
        if value is False:
            return "false"
        if value is None:
            return "none"
        return str(value)
