from . import parser as ast

class RuntimeErrorThangix(Exception):
    pass

class Environment:
    def __init__(self): self.values = {}
    def define(self, name, value): self.values[name] = value
    def get(self, name):
        if name not in self.values: raise RuntimeErrorThangix(f"Undefined variable '{name}'")
        return self.values[name]
    def assign(self, name, value):
        if name not in self.values: raise RuntimeErrorThangix(f"Undefined variable '{name}'")
        self.values[name] = value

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

    def run(self, program): self.execute(program)

    def execute(self, node):
        self.tick()
        if isinstance(node, ast.Block):
            for statement in node.statements: self.execute(statement)
        elif isinstance(node, ast.Let): self.env.define(node.name, self.evaluate(node.initializer))
        elif isinstance(node, ast.Assign): self.env.assign(node.name, self.evaluate(node.value))
        elif isinstance(node, ast.ExpressionStatement): self.evaluate(node.expression)
        elif isinstance(node, ast.If):
            if self.truthy(self.evaluate(node.condition)): self.execute(node.then_branch)
            elif node.else_branch is not None: self.execute(node.else_branch)
        elif isinstance(node, ast.While):
            while self.truthy(self.evaluate(node.condition)): self.execute(node.body)
        else: raise RuntimeErrorThangix(f"Unsupported statement: {type(node).__name__}")

    def evaluate(self, node):
        self.tick()
        if isinstance(node, ast.Literal): return node.value
        if isinstance(node, ast.Variable): return self.env.get(node.name)
        if isinstance(node, ast.Unary):
            value = self.evaluate(node.right)
            if node.operator == "-":
                self.require_number(value, "Unary '-'"); return -value
            if node.operator == "!": return not self.truthy(value)
        if isinstance(node, ast.Binary):
            left, right, op = self.evaluate(node.left), self.evaluate(node.right), node.operator
            if op == "+":
                if type(left) is str and type(right) is str: return left + right
                self.require_numbers(left, right, op); return left + right
            if op in ("-", "*", "/", "%"):
                self.require_numbers(left, right, op)
                if op == "-": return left - right
                if op == "*": return left * right
                if right == 0: raise RuntimeErrorThangix("Division or modulo by zero")
                return left / right if op == "/" else left % right
            if op in ("<", "<=", ">", ">="):
                if type(left) is not type(right) or type(left) not in (int, float, str):
                    raise RuntimeErrorThangix(f"Cannot compare {type(left).__name__} and {type(right).__name__}")
                return {"<": left < right, "<=": left <= right, ">": left > right, ">=": left >= right}[op]
            if op == "==": return type(left) is type(right) and left == right
            if op == "!=": return not (type(left) is type(right) and left == right)
        if isinstance(node, ast.Call):
            if node.name != "print": raise RuntimeErrorThangix(f"Unknown function '{node.name}'")
            values = [self.evaluate(arg) for arg in node.arguments]
            self.output(" ".join(self.stringify(value) for value in values))
            return None
        raise RuntimeErrorThangix(f"Unsupported expression: {type(node).__name__}")

    @staticmethod
    def truthy(value): return value is not None and value is not False and value != 0 and value != ""
    @staticmethod
    def require_number(value, operator):
        if type(value) not in (int, float): raise RuntimeErrorThangix(f"{operator} requires a number")
    @classmethod
    def require_numbers(cls, left, right, operator):
        cls.require_number(left, operator); cls.require_number(right, operator)
    @staticmethod
    def stringify(value):
        if value is True: return "true"
        if value is False: return "false"
        if value is None: return "null"
        return str(value)
