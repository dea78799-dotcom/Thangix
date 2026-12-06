from . import parser as ast

class RuntimeErrorThangix(Exception):
    pass

class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value

class Environment:
    def __init__(self, enclosing=None):
        self.values = {}
        self.enclosing = enclosing

    def define(self, name, value):
        self.values[name] = value

    def get(self, name):
        if name in self.values:
            return self.values[name]
        if self.enclosing is not None:
            return self.enclosing.get(name)
        raise RuntimeErrorThangix(f"Undefined variable '{name}'")

    def assign(self, name, value):
        if name in self.values:
            self.values[name] = value
            return
        if self.enclosing is not None:
            self.enclosing.assign(name, value)
            return
        raise RuntimeErrorThangix(f"Undefined variable '{name}'")

class ThangixFunction:
    def __init__(self, declaration, closure):
        self.declaration = declaration
        self.closure = closure

    def call(self, interpreter, arguments):
        if len(arguments) != len(self.declaration.parameters):
            raise RuntimeErrorThangix(
                f"Function '{self.declaration.name}' expects "
                f"{len(self.declaration.parameters)} argument(s), got {len(arguments)}"
            )
        local = Environment(self.closure)
        for name, value in zip(self.declaration.parameters, arguments):
            local.define(name, value)
        try:
            interpreter.execute_block(self.declaration.body, local)
        except ReturnSignal as signal:
            return signal.value
        return None

class Interpreter:
    def __init__(self, output=print, max_steps=100000):
        self.env = Environment()
        self.output = output
        self.max_steps = max_steps
        self.steps = 0

    def tick(self):
        self.steps += 1
        if self.steps > self.max_steps:
            raise RuntimeErrorThangix("Execution step limit exceeded")

    def run(self, program):
        try:
            self.execute(program)
        except ReturnSignal:
            raise RuntimeErrorThangix("'return' can only be used inside a function")

    def execute_block(self, block, environment):
        previous = self.env
        try:
            self.env = environment
            for statement in block.statements:
                self.execute(statement)
        finally:
            self.env = previous

    def execute(self, node):
        self.tick()
        if isinstance(node, ast.Block):
            for statement in node.statements:
                self.execute(statement)
        elif isinstance(node, ast.Function):
            self.env.define(node.name, ThangixFunction(node, self.env))
        elif isinstance(node, ast.Return):
            value = None if node.value is None else self.evaluate(node.value)
            raise ReturnSignal(value)
        elif isinstance(node, ast.Let):
            self.env.define(node.name, self.evaluate(node.initializer))
        elif isinstance(node, ast.Assign):
            self.env.assign(node.name, self.evaluate(node.value))
        elif isinstance(node, ast.IndexAssign):
            collection = self.evaluate(node.collection)
            index = self.evaluate(node.index)
            value = self.evaluate(node.value)
            self.validate_index(collection, index)
            try:
                collection[index] = value
            except IndexError:
                raise RuntimeErrorThangix("Array index out of range") from None
        elif isinstance(node, ast.ExpressionStatement):
            self.evaluate(node.expression)
        elif isinstance(node, ast.If):
            if self.truthy(self.evaluate(node.condition)):
                self.execute_block(node.then_branch, Environment(self.env))
            elif node.else_branch is not None:
                self.execute_block(node.else_branch, Environment(self.env))
        elif isinstance(node, ast.While):
            while self.truthy(self.evaluate(node.condition)):
                self.execute_block(node.body, Environment(self.env))
        else:
            raise RuntimeErrorThangix(f"Unsupported statement: {type(node).__name__}")

    def evaluate(self, node):
        self.tick()
        if isinstance(node, ast.Literal):
            return node.value
        if isinstance(node, ast.ArrayLiteral):
            return [self.evaluate(element) for element in node.elements]
        if isinstance(node, ast.Index):
            collection = self.evaluate(node.collection)
            index = self.evaluate(node.index)
            self.validate_index(collection, index)
            try:
                return collection[index]
            except IndexError:
                raise RuntimeErrorThangix("Array index out of range") from None
        if isinstance(node, ast.Variable):
            return self.env.get(node.name)
        if isinstance(node, ast.Unary):
            value = self.evaluate(node.right)
            if node.operator == "-":
                self.require_number(value, "Unary '-'")
                return -value
            if node.operator == "!":
                return not self.truthy(value)
        if isinstance(node, ast.Binary):
            left = self.evaluate(node.left)
            right = self.evaluate(node.right)
            op = node.operator
            if op == "+":
                if type(left) is str and type(right) is str:
                    return left + right
                self.require_numbers(left, right, op)
                return left + right
            if op in ("-", "*", "/", "%"):
                self.require_numbers(left, right, op)
                if op == "-": return left - right
                if op == "*": return left * right
                if right == 0: raise RuntimeErrorThangix("Division or modulo by zero")
                return left / right if op == "/" else left % right
            if op in ("<", "<=", ">", ">="):
                if type(left) is not type(right) or type(left) not in (int, float, str):
                    raise RuntimeErrorThangix(
                        f"Cannot compare {type(left).__name__} and {type(right).__name__}"
                    )
                return {"<": left < right, "<=": left <= right, ">": left > right, ">=": left >= right}[op]
            if op == "==":
                return type(left) is type(right) and left == right
            if op == "!=":
                return not (type(left) is type(right) and left == right)
        if isinstance(node, ast.Call):
            arguments = [self.evaluate(arg) for arg in node.arguments]
            if node.name == "print":
                self.output(" ".join(self.stringify(value) for value in arguments))
                return None
            if node.name == "len":
                self.require_builtin_arity("len", arguments, 1)
                value = arguments[0]
                if not isinstance(value, (list, str)):
                    raise RuntimeErrorThangix("len() requires an array or string")
                return len(value)
            if node.name == "push":
                self.require_builtin_arity("push", arguments, 2)
                array, value = arguments
                self.require_array("push", array)
                array.append(value)
                return len(array)
            if node.name == "pop":
                self.require_builtin_arity("pop", arguments, 1)
                array = arguments[0]
                self.require_array("pop", array)
                if not array:
                    raise RuntimeErrorThangix("pop() cannot remove from an empty array")
                return array.pop()
            function = self.env.get(node.name)
            if not isinstance(function, ThangixFunction):
                raise RuntimeErrorThangix(f"'{node.name}' is not a function")
            return function.call(self, arguments)
        raise RuntimeErrorThangix(f"Unsupported expression: {type(node).__name__}")

    @staticmethod
    def require_builtin_arity(name, arguments, expected):
        if len(arguments) != expected:
            raise RuntimeErrorThangix(
                f"{name}() expects {expected} argument(s), got {len(arguments)}"
            )

    @staticmethod
    def require_array(name, value):
        if not isinstance(value, list):
            raise RuntimeErrorThangix(f"{name}() requires an array")

    @staticmethod
    def validate_index(collection, index):
        if not isinstance(collection, list):
            raise RuntimeErrorThangix("Indexing requires an array")
        if type(index) is not int:
            raise RuntimeErrorThangix("Array index must be an integer")
        if index < 0:
            raise RuntimeErrorThangix("Array index cannot be negative")

    @staticmethod
    def truthy(value):
        return value is not None and value is not False and value != 0 and value != ""

    @staticmethod
    def require_number(value, operator):
        if type(value) not in (int, float):
            raise RuntimeErrorThangix(f"{operator} requires a number")

    @classmethod
    def require_numbers(cls, left, right, operator):
        cls.require_number(left, operator)
        cls.require_number(right, operator)

    @staticmethod
    def stringify(value):
        if value is True: return "true"
        if value is False: return "false"
        if value is None: return "null"
        if isinstance(value, list):
            return "[" + ", ".join(Interpreter.stringify(item) for item in value) + "]"
        return str(value)
