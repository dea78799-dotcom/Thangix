from pathlib import Path
import math
from . import parser as ast
from .stdlib import StandardModule, StandardLibraryError
from .package_modules import ModuleEnvironment, PackageModule
from .diagnostics import DiagnosticError, suggest_name

MAX_CALL_DEPTH = 40
MAX_COLLECTION_ITEMS = 100_000
MAX_STRING_LENGTH = 1_000_000
MAX_TOTAL_VALUE_ITEMS = 100_000
MAX_TOTAL_VALUE_STRING_LENGTH = 1_000_000
MAX_VALUE_NESTING_DEPTH = 100
MAX_INTEGER_BITS = 4096
BUILTIN_FUNCTION_NAMES = (
    "print", "len", "push", "pop", "upper", "lower", "trim",
    "to_string", "to_number", "contains", "starts_with", "ends_with",
    "replace", "range",
)

class RuntimeErrorThangix(DiagnosticError):
    default_category = "runtime"


class ExecutionLimitError(RuntimeErrorThangix):
    """An execution budget failure that Thangix code cannot catch."""


class _TotalPackageExecutionBudget:
    def __init__(self, limit):
        self.limit = limit
        self.steps = 0

    def consume(self):
        if self.steps + 1 > self.limit:
            raise ExecutionLimitError("Total package execution step budget exceeded", code="E0631")
        self.steps += 1


class PackageExecutionBudget:
    """Persistent per-package budget backed by a shared aggregate budget."""

    def __init__(self, package_limit, total_budget):
        self.package_limit = package_limit
        self.total_budget = total_budget
        self.steps = 0

    def consume(self):
        if self.steps + 1 > self.package_limit:
            raise ExecutionLimitError("Per-package execution step budget exceeded", code="E0631")
        self.total_budget.consume()
        self.steps += 1

class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value

class BreakSignal(Exception):
    pass

class ContinueSignal(Exception):
    pass

class ThrowSignal(Exception):
    def __init__(self, value, location=None):
        self.value = value
        self.location = location
        self.stack_trace = []

    def add_stack_frame(self, name, location):
        line, column = location if location is not None else (None, None)
        self.stack_trace.append((name, line, column))

class Environment:
    def __init__(self, enclosing=None):
        self.values = {}
        self.enclosing = enclosing

    def define(self, name, value):
        self.values[name] = value

    def available_names(self):
        names = []
        seen = set()
        environment = self
        while environment is not None and len(names) < 512:
            for name in environment.values:
                if name not in seen:
                    seen.add(name)
                    names.append(name)
                    if len(names) >= 512:
                        break
            environment = environment.enclosing
        return names

    def get(self, name):
        environment = self
        while environment is not None:
            if name in environment.values:
                return environment.values[name]
            environment = environment.enclosing
        raise RuntimeErrorThangix(
            f"Undefined variable '{name}'",
            code="E2001",
            suggestion=suggest_name(name, self.available_names()),
        )

    def assign(self, name, value):
        environment = self
        while environment is not None:
            if name in environment.values:
                environment.values[name] = value
                return
            environment = environment.enclosing
        raise RuntimeErrorThangix(
            f"Undefined variable '{name}'",
            code="E2001",
            suggestion=suggest_name(name, self.available_names()),
        )

class ThangixFunction:
    def __init__(self, declaration, closure, package_modules=None, allowed_standard_modules=None, internal_modules=None, execution_budget=None):
        self.declaration = declaration
        self.closure = closure
        self.package_modules = package_modules
        self.allowed_standard_modules = allowed_standard_modules
        self.internal_modules = internal_modules
        self.execution_budget = execution_budget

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
        previous_package_modules = interpreter.package_modules
        previous_allowed_standard_modules = interpreter.allowed_standard_modules
        previous_internal_modules = interpreter.internal_modules
        previous_execution_budget = interpreter.execution_budget
        interpreter.package_modules = self.package_modules
        interpreter.allowed_standard_modules = self.allowed_standard_modules
        interpreter.internal_modules = self.internal_modules
        interpreter.execution_budget = self.execution_budget
        interpreter.loop_depth = 0
        try:
            try:
                try:
                    interpreter.execute_block(self.declaration.body, local)
                except ReturnSignal as signal:
                    return signal.value
                except (BreakSignal, ContinueSignal):
                    raise RuntimeErrorThangix("'break' and 'continue' can only be used inside a loop", code="E2009")
                return None
            except RuntimeErrorThangix as error:
                error.add_stack_frame(self.declaration.name, interpreter.current_location)
                raise
            except ThrowSignal as signal:
                signal.add_stack_frame(self.declaration.name, interpreter.current_location)
                raise
        finally:
            interpreter.loop_depth = previous_loop_depth
            interpreter.call_depth -= 1
            interpreter.package_modules = previous_package_modules
            interpreter.allowed_standard_modules = previous_allowed_standard_modules
            interpreter.internal_modules = previous_internal_modules
            interpreter.execution_budget = previous_execution_budget

class ThangixStruct:
    def __init__(self, declaration, closure, package_modules=None, allowed_standard_modules=None, internal_modules=None, execution_budget=None):
        self.name = declaration.name
        self.fields = declaration.fields
        self.methods = {method.name: method for method in declaration.methods}
        self.closure = closure
        self.package_modules = package_modules
        self.allowed_standard_modules = allowed_standard_modules
        self.internal_modules = internal_modules
        self.execution_budget = execution_budget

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
        previous_package_modules = interpreter.package_modules
        previous_allowed_standard_modules = interpreter.allowed_standard_modules
        previous_internal_modules = interpreter.internal_modules
        previous_execution_budget = interpreter.execution_budget
        interpreter.package_modules = self.instance.struct_type.package_modules
        interpreter.allowed_standard_modules = self.instance.struct_type.allowed_standard_modules
        interpreter.internal_modules = self.instance.struct_type.internal_modules
        interpreter.execution_budget = self.instance.struct_type.execution_budget
        interpreter.loop_depth = 0
        try:
            try:
                try:
                    interpreter.execute_block(self.declaration.body, local)
                except ReturnSignal as signal:
                    return signal.value
                except (BreakSignal, ContinueSignal):
                    raise RuntimeErrorThangix("'break' and 'continue' can only be used inside a loop", code="E2009")
                return None
            except RuntimeErrorThangix as error:
                error.add_stack_frame(
                    f"{self.instance.struct_type.name}.{self.declaration.name}",
                    interpreter.current_location,
                )
                raise
            except ThrowSignal as signal:
                signal.add_stack_frame(
                    f"{self.instance.struct_type.name}.{self.declaration.name}",
                    interpreter.current_location,
                )
                raise
        finally:
            interpreter.loop_depth = previous_loop_depth
            interpreter.call_depth -= 1
            interpreter.package_modules = previous_package_modules
            interpreter.allowed_standard_modules = previous_allowed_standard_modules
            interpreter.internal_modules = previous_internal_modules
            interpreter.execution_budget = previous_execution_budget


class Interpreter:
    def __init__(self, output=print, input_fn=input, file_root=None, max_steps=100000, language_provider=None, package_modules=None, allowed_standard_modules=None, internal_modules=None, execution_budget=None):
        self.env = Environment()
        self.output = output
        self.input_fn = input_fn
        self.file_root = Path(file_root or Path.cwd()).resolve()
        self.language_provider = language_provider
        if package_modules is not None and not isinstance(package_modules, ModuleEnvironment):
            raise ValueError("package_modules must be a verified ModuleEnvironment")
        self.package_modules = package_modules
        if internal_modules is not None and type(internal_modules) is not dict:
            raise ValueError("internal_modules must be a path-to-module dictionary")
        self.internal_modules = {} if internal_modules is None else dict(internal_modules)
        if any(type(path) is not str or not isinstance(module, PackageModule) for path, module in self.internal_modules.items()):
            raise ValueError("internal_modules must contain verified module namespaces")
        if allowed_standard_modules is not None and (
            not isinstance(allowed_standard_modules, (set, frozenset, tuple, list))
            or any(type(name) is not str for name in allowed_standard_modules)
        ):
            raise ValueError("allowed_standard_modules must be a collection of module names")
        self.allowed_standard_modules = None if allowed_standard_modules is None else frozenset(allowed_standard_modules)
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps < 0:
            raise ValueError("max_steps must be a non-negative integer")
        self.max_steps = max_steps
        if execution_budget is not None and not isinstance(execution_budget, PackageExecutionBudget):
            raise ValueError("execution_budget must be a PackageExecutionBudget")
        self.execution_budget = execution_budget
        self.steps = 0
        self.max_call_depth = MAX_CALL_DEPTH
        self.call_depth = 0
        self.loop_depth = 0
        self.current_location = None
        self.last_location = None

    def tick(self):
        self.steps += 1
        if self.execution_budget is not None:
            self.execution_budget.consume()
        if self.steps > self.max_steps:
            raise ExecutionLimitError("Execution step limit exceeded", code="E2007")

    def run(self, program):
        self.steps = 0
        try:
            self.execute(program)
        except ReturnSignal:
            error = RuntimeErrorThangix("'return' can only be used inside a function", code="E2009")
            if self.last_location is not None:
                error.set_location(*self.last_location)
            raise error from None
        except ThrowSignal as signal:
            error = RuntimeErrorThangix(f"Uncaught throw: {self.stringify(signal.value)}", code="E2010")
            if signal.location is not None:
                error.set_location(*signal.location)
            elif self.last_location is not None:
                error.set_location(*self.last_location)
            error.stack_trace.extend(signal.stack_trace)
            raise error from None

    def standard_library_error(self, error):
        diagnostic = RuntimeErrorThangix(
            str(error),
            code=error.code,
            hint=error.hint,
        )
        if self.current_location is not None:
            diagnostic.set_location(*self.current_location)
        return diagnostic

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
            if self.allowed_standard_modules is not None and node.name not in self.allowed_standard_modules:
                raise RuntimeErrorThangix(
                    f"Standard module '{node.name}' is not permitted in this execution environment",
                    code="E2012",
                    hint="Use a permitted standard module or request a more privileged host execution profile.",
                )
            try:
                self.env.define(node.name, StandardModule(node.name, input_fn=self.input_fn, output=self.output, stringify=self.stringify, file_root=self.file_root, language_provider=self.language_provider))
            except StandardLibraryError as error:
                raise RuntimeErrorThangix(str(error), code="E2006", hint=error.hint) from None
        elif isinstance(node, ast.ModuleImport):
            module = self.internal_modules.get(node.path)
            if module is None:
                raise RuntimeErrorThangix(
                    f"Internal module '{node.path}' is not available in this package context",
                    code="E2013",
                    hint="Import only a verified module declared in this package source set.",
                )
            self.env.define(node.alias, module)
        elif isinstance(node, ast.PackageImport):
            if self.package_modules is None:
                raise RuntimeErrorThangix(
                    f"Package '{node.name}' is not available in the host module environment",
                    code="E2011",
                    hint="Resolve and verify the package before passing a ModuleEnvironment to the interpreter.",
                )
            try:
                self.env.define(node.alias, self.package_modules.get(node.name))
            except KeyError:
                raise RuntimeErrorThangix(
                    f"Package '{node.name}' is not present in the resolved module environment",
                    code="E2011",
                    hint="Install and resolve the exact package version before importing it.",
                ) from None
        elif isinstance(node, ast.Function):
            self.env.define(node.name, ThangixFunction(node, self.env, self.package_modules, self.allowed_standard_modules, self.internal_modules, self.execution_budget))
        elif isinstance(node, ast.Struct):
            self.env.define(node.name, ThangixStruct(node, self.env, self.package_modules, self.allowed_standard_modules, self.internal_modules, self.execution_budget))
        elif isinstance(node, ast.Return):
            value = None if node.value is None else self.evaluate(node.value)
            raise ReturnSignal(value)
        elif isinstance(node, ast.Throw):
            raise ThrowSignal(self.evaluate(node.value), self.current_location)
        elif isinstance(node, ast.TryCatch):
            try:
                self.execute_block(node.try_branch, Environment(self.env))
            except ThrowSignal as signal:
                catch_environment = Environment(self.env)
                catch_environment.define(node.catch_name, signal.value)
                self.execute_block(node.catch_branch, catch_environment)
            except RuntimeErrorThangix as error:
                if isinstance(error, ExecutionLimitError):
                    raise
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
                raise RuntimeErrorThangix(
                    f"Undefined property '{node.name}'",
                    code="E2008",
                    suggestion=suggest_name(node.name, instance.fields),
                )
            value = self.evaluate(node.value)
            previous = instance.fields[node.name]
            instance.fields[node.name] = value
            try:
                self._validate_value(instance.fields)
            except RuntimeErrorThangix:
                instance.fields[node.name] = previous
                raise
        elif isinstance(node, ast.IndexAssign):
            collection = self.evaluate(node.collection)
            index = self.evaluate(node.index)
            value = self.evaluate(node.value)
            if isinstance(collection, dict):
                self.validate_dictionary_key(index)
                if index not in collection and len(collection) >= MAX_COLLECTION_ITEMS:
                    raise RuntimeErrorThangix("Dictionary exceeds 100000 item limit", code="E2007")
                had_key = index in collection
                previous = collection.get(index)
                collection[index] = value
                try:
                    self._validate_value(collection)
                except RuntimeErrorThangix:
                    if had_key:
                        collection[index] = previous
                    else:
                        del collection[index]
                    raise
            else:
                if not isinstance(collection, list):
                    raise RuntimeErrorThangix("Indexed assignment requires an array or dictionary", code="E2002")
                self.validate_index(collection, index)
                try:
                    previous = collection[index]
                except IndexError:
                    raise RuntimeErrorThangix("Array index out of range", code="E2004") from None
                collection[index] = value
                try:
                    self._validate_value(collection)
                except RuntimeErrorThangix:
                    collection[index] = previous
                    raise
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
                self._validate_string_size(node.value)
            elif type(node.value) in (int, float):
                self._validate_number_result(node.value)
            return node.value
        if isinstance(node, ast.ArrayLiteral):
            if len(node.elements) > MAX_COLLECTION_ITEMS:
                raise RuntimeErrorThangix("Array exceeds 100000 item limit", code="E2007")
            result = [self.evaluate(element) for element in node.elements]
            self._validate_value(result)
            return result
        if isinstance(node, ast.DictionaryLiteral):
            if len(node.entries) > MAX_COLLECTION_ITEMS:
                raise RuntimeErrorThangix("Dictionary exceeds 100000 item limit", code="E2007")
            for key, _ in node.entries:
                self._validate_string_size(key)
            result = {key: self.evaluate(value) for key, value in node.entries}
            self._validate_value(result)
            return result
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
                    raise self.standard_library_error(error) from None
            if isinstance(instance, PackageModule):
                try:
                    return instance.get(node.name)
                except KeyError:
                    raise RuntimeErrorThangix(
                        f"Package '{instance.name}' does not export '{node.name}'",
                        code="E2008",
                        suggestion=suggest_name(node.name, instance.export_names),
                    ) from None
            if not isinstance(instance, ThangixInstance):
                raise RuntimeErrorThangix("Only struct instances have properties", code="E2002")
            if node.name not in instance.fields:
                raise RuntimeErrorThangix(
                    f"Undefined property '{node.name}'",
                    code="E2008",
                    suggestion=suggest_name(node.name, instance.fields),
                )
            return instance.fields[node.name]
        if isinstance(node, ast.MethodCall):
            instance = self.evaluate(node.object)
            arguments = [self.evaluate(arg) for arg in node.arguments]
            if isinstance(instance, StandardModule):
                try:
                    if instance.name == "list" and node.name == "push" and len(arguments) == 2 and isinstance(arguments[0], list) and len(arguments[0]) < MAX_COLLECTION_ITEMS:
                        self._validate_value(arguments[0], additional_items=(arguments[1],))
                    result = instance.call(node.name, arguments)
                    self._validate_value(result)
                    return result
                except StandardLibraryError as error:
                    raise self.standard_library_error(error) from None
            if isinstance(instance, PackageModule):
                try:
                    exported = instance.get(node.name)
                except KeyError:
                    raise RuntimeErrorThangix(
                        f"Package '{instance.name}' does not export '{node.name}'",
                        code="E2008",
                        suggestion=suggest_name(node.name, instance.export_names),
                    ) from None
                if isinstance(exported, ThangixFunction):
                    result = exported.call(self, arguments)
                    self._validate_value(result)
                    return result
                if isinstance(exported, ThangixStruct):
                    return exported.instantiate(arguments)
                raise RuntimeErrorThangix(
                    f"Package export '{node.name}' is not callable",
                    code="E2002",
                )
            if not isinstance(instance, ThangixInstance):
                raise RuntimeErrorThangix("Only struct instances have methods", code="E2002")
            method = instance.struct_type.methods.get(node.name)
            if method is None:
                raise RuntimeErrorThangix(
                    f"Undefined method '{node.name}'",
                    code="E2008",
                    suggestion=suggest_name(node.name, instance.struct_type.methods),
                )
            return BoundMethod(method, instance.struct_type.closure, instance).call(self, arguments)
        if isinstance(node, ast.Unary):
            value = self.evaluate(node.right)
            if node.operator == "-":
                self.require_number(value, "Unary '-'")
                return self._validate_number_result(-value)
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
                    if len(left) + len(right) > MAX_STRING_LENGTH:
                        raise RuntimeErrorThangix("String exceeds 1000000 character limit", code="E2007")
                    return left + right
                self.require_numbers(left, right, op)
                if type(left) is int and type(right) is int and max(left.bit_length(), right.bit_length()) > MAX_INTEGER_BITS:
                    raise RuntimeErrorThangix("Integer exceeds 4096-bit limit", code="E2007")
                return self._validate_number_result(left + right)
            if op in ("-", "*", "/", "%"):
                self.require_numbers(left, right, op)
                if type(left) is int and type(right) is int:
                    if max(left.bit_length(), right.bit_length()) > MAX_INTEGER_BITS:
                        raise RuntimeErrorThangix("Integer exceeds 4096-bit limit", code="E2007")
                    if op == "*" and left and right and left.bit_length() + right.bit_length() > MAX_INTEGER_BITS + 1:
                        raise RuntimeErrorThangix("Integer multiplication exceeds 4096-bit limit", code="E2007")
                if right == 0:
                    raise RuntimeErrorThangix("Division or modulo by zero", code="E2003")
                try:
                    if op == "-": result = left - right
                    elif op == "*": result = left * right
                    elif op == "/": result = left / right
                    else: result = left % right
                except OverflowError:
                    raise RuntimeErrorThangix("Numeric result exceeds supported range", code="E2007") from None
                return self._validate_number_result(result)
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
                self.output(" ".join(self.stringify(value) for value in arguments))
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
                    raise RuntimeErrorThangix("Array exceeds 100000 item limit", code="E2007")
                self._validate_value(array, additional_items=(value,))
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
                    result = self.stringify(value)
                    self._validate_string_size(result)
                    return result
                if node.name == "to_number":
                    if type(value) in (int, float):
                        return self._validate_number_result(value)
                    if type(value) is not str:
                        raise RuntimeErrorThangix("to_number() requires a string or number", code="E2002")
                    if len(value) > 1234:
                        raise RuntimeErrorThangix("Numeric conversion exceeds 1234 character limit", code="E2007")
                    try:
                        result = float(value) if any(ch in value for ch in ".eE") else int(value)
                        return self._validate_number_result(result)
                    except ValueError:
                        raise RuntimeErrorThangix("to_number() cannot convert this string", code="E2002") from None
                if type(value) is not str:
                    raise RuntimeErrorThangix(f"{node.name}() requires a string", code="E2002")
                if node.name == "upper": result = value.upper()
                elif node.name == "lower": result = value.lower()
                else: result = value.strip()
                self._validate_string_size(result)
                return result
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
                result_length = len(value) + max(0, value.count(old)) * (len(new) - len(old))
                if result_length > MAX_STRING_LENGTH:
                    raise RuntimeErrorThangix("String exceeds 1000000 character limit", code="E2007")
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
                if result_length > MAX_COLLECTION_ITEMS:
                    raise RuntimeErrorThangix("range() result exceeds execution limit (100000 item limit)", code="E2007")
                return list(range(start, stop, step))
            try:
                function = self.env.get(node.name)
            except RuntimeErrorThangix as error:
                error.suggestion = suggest_name(
                    node.name,
                    (*BUILTIN_FUNCTION_NAMES, *self.env.available_names()),
                )
                raise
            if isinstance(function, ThangixStruct):
                return function.instantiate(arguments)
            if not isinstance(function, ThangixFunction):
                raise RuntimeErrorThangix(f"'{node.name}' is not a function", code="E2001")
            return function.call(self, arguments)
        raise RuntimeErrorThangix(f"Unsupported expression: {type(node).__name__}", code="E2099")

    @staticmethod
    def _validate_number_result(value):
        if type(value) is int:
            if value.bit_length() > MAX_INTEGER_BITS:
                raise RuntimeErrorThangix("Integer exceeds 4096-bit limit", code="E2007")
        elif type(value) is float and not math.isfinite(value):
            raise RuntimeErrorThangix("Numeric result must be finite", code="E2007")
        return value

    @staticmethod
    def _validate_string_size(value):
        if len(value) > MAX_STRING_LENGTH:
            raise RuntimeErrorThangix("String exceeds 1000000 character limit", code="E2007")

    @classmethod
    def _validate_value(cls, value, additional_items=()):
        pending = [(value, 1, False), *((item, 2, False) for item in additional_items)]
        active = set()
        seen_depth = {}
        counted_containers = set()
        seen_strings = set()
        total_items = 0
        total_string_length = 0

        while pending:
            current, depth, exiting = pending.pop()
            if isinstance(current, (list, dict, ThangixInstance)):
                identity = id(current)
                if exiting:
                    active.remove(identity)
                    continue
                if depth > MAX_VALUE_NESTING_DEPTH:
                    raise RuntimeErrorThangix(
                        "Nested value graph nesting exceeds 100 levels (100 level nesting depth limit)",
                        code="E2007",
                    )
                if identity in active:
                    continue
                if seen_depth.get(identity, -1) >= depth:
                    continue
                seen_depth[identity] = depth
                active.add(identity)
                pending.append((current, depth, True))

                if identity not in counted_containers:
                    counted_containers.add(identity)
                    if isinstance(current, (list, dict)):
                        if len(current) > MAX_COLLECTION_ITEMS:
                            kind = "Array" if isinstance(current, list) else "Dictionary"
                            raise RuntimeErrorThangix(f"{kind} exceeds 100000 item limit", code="E2007")
                        total_items += len(current)
                        if current is value:
                            total_items += len(additional_items)
                    else:
                        total_items += len(current.fields)
                    if total_items > MAX_TOTAL_VALUE_ITEMS:
                        raise RuntimeErrorThangix(
                            "Nested value graph exceeds 100000 item limit (total collection item limit)",
                            code="E2007",
                        )

                if isinstance(current, list):
                    pending.extend((item, depth + 1, False) for item in current)
                elif isinstance(current, dict):
                    pending.extend((item, depth + 1, False) for item in current.keys())
                    pending.extend((item, depth + 1, False) for item in current.values())
                else:
                    pending.extend((item, depth + 1, False) for item in current.fields.values())
            elif type(current) is str:
                cls._validate_string_size(current)
                identity = id(current)
                if identity not in seen_strings:
                    seen_strings.add(identity)
                    total_string_length += len(current)
                    if total_string_length > MAX_TOTAL_VALUE_STRING_LENGTH:
                        raise RuntimeErrorThangix(
                            "Nested value graph exceeds 1000000 total string character limit",
                            code="E2007",
                        )
            elif type(current) in (int, float):
                cls._validate_number_result(current)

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
        active = set()

        def render(current, depth):
            if depth > 100:
                raise RuntimeErrorThangix("Value nesting exceeds 100 level limit", code="E2007")

            if isinstance(current, (list, dict)):
                identity = id(current)
                if identity in active:
                    raise RuntimeErrorThangix("Cannot stringify a cyclic value", code="E2007")
                active.add(identity)
                try:
                    if isinstance(current, list):
                        parts = []
                        length = 2
                        for item in current:
                            rendered = render(item, depth + 1)
                            addition = len(rendered) + (2 if parts else 0)
                            if length + addition > MAX_STRING_LENGTH:
                                raise RuntimeErrorThangix("Stringified value exceeds 1000000 character limit", code="E2007")
                            parts.append(rendered)
                            length += addition
                        return "[" + ", ".join(parts) + "]"

                    parts = []
                    length = 2
                    for key, item in current.items():
                        rendered = f"{key!r}: {render(item, depth + 1)}"
                        addition = len(rendered) + (2 if parts else 0)
                        if length + addition > MAX_STRING_LENGTH:
                            raise RuntimeErrorThangix("Stringified value exceeds 1000000 character limit", code="E2007")
                        parts.append(rendered)
                        length += addition
                    return "{" + ", ".join(parts) + "}"
                finally:
                    active.remove(identity)

            if current is True:
                result = "true"
            elif current is False:
                result = "false"
            elif current is None:
                result = "null"
            elif isinstance(current, ThangixInstance):
                result = f"<{current.struct_type.name} instance>"
            elif isinstance(current, ThangixStruct):
                result = f"<struct {current.name}>"
            else:
                result = str(current)

            if len(result) > MAX_STRING_LENGTH:
                raise RuntimeErrorThangix("Stringified value exceeds 1000000 character limit", code="E2007")
            return result

        return render(value, 0)
