from pathlib import Path
from . import parser as ast
from .stdlib import StandardModule, StandardLibraryError
from .diagnostics import DiagnosticError

MAX_CALL_DEPTH = 40
MAX_COLLECTION_ITEMS = 100_000
MAX_STRING_LENGTH = 1_000_000
MAX_INTEGER_BITS = 4_096

class RuntimeErrorThangix(DiagnosticError):
    default_category = "runtime"

class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value

class BreakSignal(Exception):
    pass

class ContinueSignal(Exception):
    pass

class ThrowSignal(Exception):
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
        raise RuntimeErrorThangix(f"Undefined variable '{name}'", code="E2001")

    def assign(self, name, value):
        if name in self.values:
            self.values[name] = value
            return
        if self.enclosing is not None:
            self.enclosing.assign(name, value)
            return
        raise RuntimeErrorThangix(f"Undefined variable '{name}'", code="E2001")

class ThangixFunction:
    def __init__(self, declaration, closure):
        self.declaration = declaration
        self.closure = closure

    def call(self, interpreter, arguments):
        if len(arguments) != len(self.declaration.parameters):
            raise RuntimeErrorThangix(
                f"Function '{self.declaration.name}' expects "
                f"{len(self.declaration.parameters)} argument(s), got {len(arguments)}", code="E2005"
            )
        local = Environment(self.closure)
        for name, value in zip(self.declaration.parameters, arguments):
            local.define(name, value)
        if interpreter.call_depth >= interpreter.max_call_depth:
            raise RuntimeErrorThangix("Function call depth limit exceeded", code="E2007")
        interpreter.call_depth += 1
        previous_loop_depth = interpreter.loop_depth
        interpreter.loop_depth = 0
        try:
            try:
                interpreter.execute_block(self.declaration.body, local)
            except ReturnSignal as signal:
                return signal.value
            except (BreakSignal, ContinueSignal):
                raise RuntimeErrorThangix("'break' and 'continue' can only be used inside a loop", code="E2009")
            return None
        finally:
            interpreter.loop_depth = previous_loop_depth
            interpreter.call_depth -= 1

class ThangixStruct:
    def __init__(self, declaration, closure):
        self.name = declaration.name
        self.fields = declaration.fields
        self.methods = {method.name: method for method in declaration.methods}
        self.closure = closure

    def instantiate(self, arguments):
        if arguments:
            raise RuntimeErrorThangix(
                f"Struct '{self.name}' expects 0 constructor argument(s), got {len(arguments)}", code="E2005"
            )
        return ThangixInstance(self)


class ThangixInstance:
    def __init__(self, struct_type):
        self.struct_type = struct_type
        self.fields = {name: None for name in struct_type.fields}


class BoundMethod:
    def __init__(self, declaration, closure, instance):
        self.declaration = declaration
        self.closure = closure
        self.instance = instance

    def call(self, interpreter, arguments):
        if len(arguments) != len(self.declaration.parameters):
            raise RuntimeErrorThangix(
                f"Method '{self.declaration.name}' expects "
                f"{len(self.declaration.parameters)} argument(s), got {len(arguments)}", code="E2005"
            )
        local = Environment(self.closure)
        local.define("self", self.instance)
        for name, value in zip(self.declaration.parameters, arguments):
            local.define(name, value)
        if interpreter.call_depth >= interpreter.max_call_depth:
            raise RuntimeErrorThangix("Function call depth limit exceeded", code="E2007")
        interpreter.call_depth += 1
        previous_loop_depth = interpreter.loop_depth
        interpreter.loop_depth = 0
        try:
            try:
                interpreter.execute_block(self.declaration.body, local)
            except ReturnSignal as signal:
                return signal.value
            except (BreakSignal, ContinueSignal):
                raise RuntimeErrorThangix("'break' and 'continue' can only be used inside a loop", code="E2009")
            return None
        finally:
            interpreter.loop_depth = previous_loop_depth
            interpreter.call_depth -= 1


class Interpreter:
    def __init__(self, output=print, input_fn=input, file_root=None, max_steps=100000):
        self.env = Environment()
        self.output = output
        self.input_fn = input_fn
        self.file_root = Path(file_root or Path.cwd()).resolve()
        self.max_steps = max_steps
        self.steps = 0
        self.max_call_depth = MAX_CALL_DEPTH
        self.call_depth = 0
        self.loop_depth = 0
        self.current_location = None
        self.last_location = None

    def tick(self):
        self.steps += 1
        if self.steps > self.max_steps:
            raise RuntimeErrorThangix("Execution step limit exceeded", code="E2007")

    def run(self, program):
        try:
            self.execute(program)
        except (RecursionError, MemoryError):
            raise RuntimeErrorThangix(
                "Runtime resource limit exceeded", code="E2007"
            ) from None
        except ReturnSignal:
            error = RuntimeErrorThangix("'return' can only be used inside a function", code="E2009")
            if self.last_location is not None:
                error.set_location(*self.last_location)
            raise error from None
        except ThrowSignal as signal:
            error = RuntimeErrorThangix(f"Uncaught throw: {self.stringify(signal.value)}", code="E2010")
            if self.last_location is not None:
                error.set_location(*self.last_location)
            raise error from None

    def execute_block(self, block, environment):
        previous = self.env
        try:
            self.env = environment
            for statement in block.statements:
                self.execute(statement)
        finally:
            self.env = previous

    def execute(self, node):
        if isinstance(node, ast.Located):
            previous_location = self.current_location
            self.current_location = (node.line, node.column)
            try:
                self.execute(node.statement)
            except RuntimeErrorThangix as error:
                error.set_location(node.line, node.column)
                raise
            finally:
                self.last_location = (node.line, node.column)
                self.current_location = previous_location
            return
        self.tick()
        if isinstance(node, ast.Block):
            for statement in node.statements:
                self.execute(statement)
        elif isinstance(node, ast.Import):
            try:
                self.env.define(node.name, StandardModule(node.name, input_fn=self.input_fn, output=self.output, stringify=self.stringify, file_root=self.file_root))
            except StandardLibraryError as error:
                raise RuntimeErrorThangix(str(error), code="E2006") from None
        elif isinstance(node, ast.Function):
            self.env.define(node.name, ThangixFunction(node, self.env))
        elif isinstance(node, ast.Struct):
            self.env.define(node.name, ThangixStruct(node, self.env))
        elif isinstance(node, ast.Return):
            value = None if node.value is None else self.evaluate(node.value)
            raise ReturnSignal(value)
        elif isinstance(node, ast.Throw):
            raise ThrowSignal(self.evaluate(node.value))
        elif isinstance(node, ast.TryCatch):
            try:
                self.execute_block(node.try_branch, Environment(self.env))
            except ThrowSignal as signal:
                catch_environment = Environment(self.env)
                catch_environment.define(node.catch_name, signal.value)
                self.execute_block(node.catch_branch, catch_environment)
            except RuntimeErrorThangix as error:
                catch_environment = Environment(self.env)
                catch_environment.define(node.catch_name, str(error))
                self.execute_block(node.catch_branch, catch_environment)
        elif isinstance(node, ast.Break):
            if self.loop_depth == 0:
                raise RuntimeErrorThangix("'break' can only be used inside a loop", code="E2009")
            raise BreakSignal()
        elif isinstance(node, ast.Continue):
            if self.loop_depth == 0:
                raise RuntimeErrorThangix("'continue' can only be used inside a loop", code="E2009")
            raise ContinueSignal()
        elif isinstance(node, ast.Let):
            self.env.define(node.name, self.evaluate(node.initializer))
        elif isinstance(node, ast.Assign):
            self.env.assign(node.name, self.evaluate(node.value))
        elif isinstance(node, ast.Set):
            instance = self.evaluate(node.object)
            if not isinstance(instance, ThangixInstance):
                raise RuntimeErrorThangix("Only struct instances have assignable properties", code="E2002")
            if node.name not in instance.fields:
                raise RuntimeErrorThangix(f"Undefined property '{node.name}'", code="E2008")
            instance.fields[node.name] = self.evaluate(node.value)
        elif isinstance(node, ast.IndexAssign):
            collection = self.evaluate(node.collection)
            index = self.evaluate(node.index)
            value = self.evaluate(node.value)
            if isinstance(collection, dict):
                self.validate_dictionary_key(index)
                if index not in collection and len(collection) >= MAX_COLLECTION_ITEMS:
                    raise RuntimeErrorThangix("Dictionary item limit exceeded", code="E2007")
                collection[index] = value
            else:
                if not isinstance(collection, list):
                    raise RuntimeErrorThangix("Indexed assignment requires an array or dictionary", code="E2002")
                self.validate_index(collection, index)
                try:
                    collection[index] = value
                except IndexError:
                    raise RuntimeErrorThangix("Array index out of range", code="E2004") from None
        elif isinstance(node, ast.ExpressionStatement):
            self.evaluate(node.expression)
        elif isinstance(node, ast.If):
            if self.truthy(self.evaluate(node.condition)):
                self.execute_block(node.then_branch, Environment(self.env))
            elif node.else_branch is not None:
                self.execute_block(node.else_branch, Environment(self.env))
        elif isinstance(node, ast.While):
            self.loop_depth += 1
            try:
                while self.truthy(self.evaluate(node.condition)):
                    try:
                        self.execute_block(node.body, Environment(self.env))
                    except ContinueSignal:
                        continue
                    except BreakSignal:
                        break
            finally:
                self.loop_depth -= 1
        elif isinstance(node, ast.For):
            iterable = self.evaluate(node.iterable)
            if not isinstance(iterable, (list, str, dict)):
                raise RuntimeErrorThangix("for loop requires an array, string, or dictionary", code="E2002")
            if isinstance(iterable, dict):
                iterable = list(iterable.keys())
            loop_environment = Environment(self.env)
            self.loop_depth += 1
            try:
                for value in iterable:
                    self.tick()
                    loop_environment.define(node.name, value)
                    try:
                        self.execute_block(node.body, Environment(loop_environment))
                    except ContinueSignal:
                        continue
                    except BreakSignal:
                        break
            finally:
                self.loop_depth -= 1
        else:
            raise RuntimeErrorThangix(f"Unsupported statement: {type(node).__name__}", code="E2099")

    def evaluate(self, node):
        self.tick()
        if isinstance(node, ast.Literal):
            if type(node.value) is str:
                self.check_string_size(node.value)
            elif type(node.value) is int:
                self.check_integer_size(node.value)
            return node.value
        if isinstance(node, ast.ArrayLiteral):
            self.check_collection_size(len(node.elements))
            return [self.evaluate(element) for element in node.elements]
        if isinstance(node, ast.DictionaryLiteral):
            self.check_collection_size(len(node.entries))
            return {key: self.evaluate(value) for key, value in node.entries}
        if isinstance(node, ast.Index):
            collection = self.evaluate(node.collection)
            index = self.evaluate(node.index)
            if isinstance(collection, dict):
                self.validate_dictionary_key(index)
                if index not in collection:
                    raise RuntimeErrorThangix(f"Dictionary key not found: '{index}'", code="E2004")
                return collection[index]
            self.validate_index(collection, index)
            try:
                return collection[index]
            except IndexError:
                label = "String" if type(collection) is str else "Array"
                raise RuntimeErrorThangix(f"{label} index out of range", code="E2004") from None
        if isinstance(node, ast.Variable):
            return self.env.get(node.name)
        if isinstance(node, ast.Get):
            instance = self.evaluate(node.object)
            if isinstance(instance, StandardModule):
                try:
                    return instance.get(node.name)
                except StandardLibraryError as error:
                    raise RuntimeErrorThangix(str(error)) from None
            if not isinstance(instance, ThangixInstance):
                raise RuntimeErrorThangix("Only struct instances have properties", code="E2002")
            if node.name not in instance.fields:
                raise RuntimeErrorThangix(f"Undefined property '{node.name}'", code="E2008")
            return instance.fields[node.name]
        if isinstance(node, ast.MethodCall):
            instance = self.evaluate(node.object)
            arguments = [self.evaluate(arg) for arg in node.arguments]
            if isinstance(instance, StandardModule):
                try:
                    return instance.call(node.name, arguments)
                except StandardLibraryError as error:
                    raise RuntimeErrorThangix(str(error)) from None
            if not isinstance(instance, ThangixInstance):
                raise RuntimeErrorThangix("Only struct instances have methods", code="E2002")
            method = instance.struct_type.methods.get(node.name)
            if method is None:
                raise RuntimeErrorThangix(f"Undefined method '{node.name}'", code="E2008")
            return BoundMethod(method, instance.struct_type.closure, instance).call(self, arguments)
        if isinstance(node, ast.Unary):
            value = self.evaluate(node.right)
            if node.operator == "-":
                self.require_number(value, "Unary '-'")
                return -value
            if node.operator == "!":
                return not self.truthy(value)
        if isinstance(node, ast.Binary):
            left = self.evaluate(node.left)
            op = node.operator
            if op == "and":
                return self.truthy(left) and self.truthy(self.evaluate(node.right))
            if op == "or":
                return self.truthy(left) or self.truthy(self.evaluate(node.right))
            right = self.evaluate(node.right)
            if op == "+":
                if type(left) is str and type(right) is str:
                    self.check_string_size(left, len(right))
                    return left + right
                self.require_numbers(left, right, op)
                result = left + right
                if type(result) is int:
                    self.check_integer_size(result)
                return result
            if op in ("-", "*", "/", "%"):
                self.require_numbers(left, right, op)
                if op == "-":
                    result = left - right
                    if type(result) is int:
                        self.check_integer_size(result)
                    return result
                if op == "*":
                    if type(left) is int and type(right) is int and left.bit_length() + right.bit_length() > MAX_INTEGER_BITS + 1:
                        raise RuntimeErrorThangix("Integer size limit exceeded", code="E2007")
                    result = left * right
                    if type(result) is int:
                        self.check_integer_size(result)
                    return result
                if right == 0: raise RuntimeErrorThangix("Division or modulo by zero", code="E2003")
                return left / right if op == "/" else left % right
            if op in ("<", "<=", ">", ">="):
                if type(left) is not type(right) or type(left) not in (int, float, str):
                    raise RuntimeErrorThangix(
                        f"Cannot compare {type(left).__name__} and {type(right).__name__}", code="E2002"
                    )
                return {"<": left < right, "<=": left <= right, ">": left > right, ">=": left >= right}[op]
            if op == "==":
                return type(left) is type(right) and left == right
            if op == "!=":
                return not (type(left) is type(right) and left == right)
        if isinstance(node, ast.Call):
            arguments = [self.evaluate(arg) for arg in node.arguments]
            if node.name == "print":
                parts = [self.stringify(value) for value in arguments]
                if sum(map(len, parts)) + max(0, len(parts) - 1) > MAX_STRING_LENGTH:
                    raise RuntimeErrorThangix("Print output length limit exceeded", code="E2007")
                self.output(" ".join(parts))
                return None
            if node.name == "len":
                self.require_builtin_arity("len", arguments, 1)
                value = arguments[0]
                if not isinstance(value, (list, str, dict)):
                    raise RuntimeErrorThangix("len() requires an array, string, or dictionary", code="E2002")
                return len(value)
            if node.name == "push":
                self.require_builtin_arity("push", arguments, 2)
                array, value = arguments
                self.require_array("push", array)
                if len(array) >= MAX_COLLECTION_ITEMS:
                    raise RuntimeErrorThangix("Array item limit exceeded", code="E2007")
                array.append(value)
                return len(array)
            if node.name == "pop":
                self.require_builtin_arity("pop", arguments, 1)
                array = arguments[0]
                self.require_array("pop", array)
                if not array:
                    raise RuntimeErrorThangix("pop() cannot remove from an empty array", code="E2004")
                return array.pop()
            if node.name in ("upper", "lower", "trim", "to_string", "to_number"):
                self.require_builtin_arity(node.name, arguments, 1)
                value = arguments[0]
                if node.name == "to_string":
                    return self.stringify(value)
                if node.name == "to_number":
                    if type(value) in (int, float):
                        return value
                    if type(value) is not str:
                        raise RuntimeErrorThangix("to_number() requires a string or number", code="E2002")
                    try:
                        return float(value) if any(ch in value for ch in ".eE") else int(value)
                    except ValueError:
                        raise RuntimeErrorThangix("to_number() cannot convert this string", code="E2002") from None
                if type(value) is not str:
                    raise RuntimeErrorThangix(f"{node.name}() requires a string", code="E2002")
                if node.name == "upper": return value.upper()
                if node.name == "lower": return value.lower()
                return value.strip()
            if node.name in ("contains", "starts_with", "ends_with"):
                self.require_builtin_arity(node.name, arguments, 2)
                value, part = arguments
                if type(value) is not str or type(part) is not str:
                    raise RuntimeErrorThangix(f"{node.name}() requires two strings", code="E2002")
                if node.name == "contains": return part in value
                if node.name == "starts_with": return value.startswith(part)
                return value.endswith(part)
            if node.name == "replace":
                self.require_builtin_arity("replace", arguments, 3)
                value, old, new = arguments
                if any(type(item) is not str for item in arguments):
                    raise RuntimeErrorThangix("replace() requires three strings", code="E2002")
                if old == "":
                    raise RuntimeErrorThangix("replace() search string cannot be empty", code="E2002")
                return value.replace(old, new)
            if node.name == "range":
                if not 1 <= len(arguments) <= 3:
                    raise RuntimeErrorThangix(f"range() expects 1 to 3 argument(s), got {len(arguments)}", code="E2005")
                if any(type(value) is not int for value in arguments):
                    raise RuntimeErrorThangix("range() arguments must be integers", code="E2002")
                if len(arguments) == 1:
                    start, stop, step = 0, arguments[0], 1
                elif len(arguments) == 2:
                    start, stop = arguments
                    step = 1
                else:
                    start, stop, step = arguments
                if step == 0:
                    raise RuntimeErrorThangix("range() step cannot be zero", code="E2002")
                if step > 0:
                    result_length = max(0, (stop - start + step - 1) // step)
                else:
                    result_length = max(0, (start - stop - step - 1) // (-step))
                if result_length > min(self.max_steps, MAX_COLLECTION_ITEMS):
                    raise RuntimeErrorThangix("range() result exceeds execution limit", code="E2007")
                return list(range(start, stop, step))
            function = self.env.get(node.name)
            if isinstance(function, ThangixStruct):
                return function.instantiate(arguments)
            if not isinstance(function, ThangixFunction):
                raise RuntimeErrorThangix(f"'{node.name}' is not a function", code="E2001")
            return function.call(self, arguments)
        raise RuntimeErrorThangix(f"Unsupported expression: {type(node).__name__}", code="E2099")

    @staticmethod
    def check_string_size(value, additional_length=0):
        if len(value) + additional_length > MAX_STRING_LENGTH:
            raise RuntimeErrorThangix("String length limit exceeded", code="E2007")

    @staticmethod
    def check_collection_size(size):
        if size > MAX_COLLECTION_ITEMS:
            raise RuntimeErrorThangix("Collection item limit exceeded", code="E2007")

    @staticmethod
    def check_integer_size(value):
        if value.bit_length() > MAX_INTEGER_BITS:
            raise RuntimeErrorThangix("Integer size limit exceeded", code="E2007")

    @staticmethod
    def require_builtin_arity(name, arguments, expected):
        if len(arguments) != expected:
            raise RuntimeErrorThangix(
                f"{name}() expects {expected} argument(s), got {len(arguments)}"
            )

    @staticmethod
    def require_array(name, value):
        if not isinstance(value, list):
            raise RuntimeErrorThangix(f"{name}() requires an array", code="E2002")

    @staticmethod
    def validate_dictionary_key(index):
        if type(index) is not str:
            raise RuntimeErrorThangix("Dictionary key must be a string", code="E2002")

    @staticmethod
    def validate_index(collection, index):
        if not isinstance(collection, (list, str)):
            raise RuntimeErrorThangix("Indexing requires an array or string", code="E2002")
        if type(index) is not int:
            raise RuntimeErrorThangix("Array index must be an integer", code="E2002")
        if index < 0:
            raise RuntimeErrorThangix("Array index cannot be negative", code="E2004")

    @staticmethod
    def truthy(value):
        return value is not None and value is not False and value != 0 and value != ""

    @staticmethod
    def require_number(value, operator):
        if type(value) not in (int, float):
            raise RuntimeErrorThangix(f"{operator} requires a number", code="E2002")

    @classmethod
    def require_numbers(cls, left, right, operator):
        cls.require_number(left, operator)
        cls.require_number(right, operator)

    @staticmethod
    def stringify(value):
        if value is True:
            result = "true"
        elif value is False:
            result = "false"
        elif value is None:
            result = "null"
        elif isinstance(value, list):
            parts = []
            total = 2
            for item in value:
                rendered = Interpreter.stringify(item)
                total += len(rendered) + (2 if parts else 0)
                if total > MAX_STRING_LENGTH:
                    raise RuntimeErrorThangix("String length limit exceeded", code="E2007")
                parts.append(rendered)
            result = "[" + ", ".join(parts) + "]"
        elif isinstance(value, dict):
            parts = []
            total = 2
            for key, item in value.items():
                rendered = f"{key!r}: {Interpreter.stringify(item)}"
                total += len(rendered) + (2 if parts else 0)
                if total > MAX_STRING_LENGTH:
                    raise RuntimeErrorThangix("String length limit exceeded", code="E2007")
                parts.append(rendered)
            result = "{" + ", ".join(parts) + "}"
        elif isinstance(value, ThangixInstance):
            result = f"<{value.struct_type.name} instance>"
        elif isinstance(value, ThangixStruct):
            result = f"<struct {value.name}>"
        else:
            result = str(value)
        if len(result) > MAX_STRING_LENGTH:
            raise RuntimeErrorThangix("String length limit exceeded", code="E2007")
        return result
