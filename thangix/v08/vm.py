"""Register-based bytecode virtual machine for Thangix v0.8."""
from dataclasses import dataclass

from .bytecode import (
    BCFunction, BCInstruction, BCTerminator, BytecodeProgram, verify_program,
)
from .numeric import NumericError, NumericValue, make_numeric, numeric_binary, unwrap


class BytecodeRuntimeError(Exception):
    """Raised when Thangix bytecode fails during execution."""


@dataclass
class VMRecord:
    type_name: str
    fields: dict


class BytecodeVM:
    def __init__(self, program, output=print, max_steps=100000, max_call_depth=256):
        verify_program(program)
        self.program = program
        self.output = output
        self.max_steps = max_steps
        self.max_call_depth = max_call_depth
        self.steps = 0
        self.functions = {}
        self.records = {}
        self.module_imports = {}
        for module in program.modules:
            self.module_imports[module.module_name] = {
                name for item in module.imports for name in item.names
            }
            for declaration in module.declarations:
                if isinstance(declaration, BCFunction):
                    self.functions.setdefault((module.module_name, declaration.name), declaration)
                elif hasattr(declaration, "fields"):
                    self.records.setdefault((module.module_name, declaration.name), declaration)

    def run(self):
        module = next(item for item in self.program.modules
                      if item.module_name == self.program.entry_module)
        entry = next(item for item in module.declarations
                     if isinstance(item, BCFunction) and item.entry)
        self._call(module.module_name, entry, ())
        return None

    def _tick(self):
        self.steps += 1
        if self.steps > self.max_steps:
            raise BytecodeRuntimeError("Execution step limit exceeded")

    def _resolve(self, module_name, name, records=False):
        table = self.records if records else self.functions
        local = table.get((module_name, name))
        if local is not None:
            return local
        if name not in self.module_imports.get(module_name, set()):
            raise BytecodeRuntimeError(f"Name '{name}' is not visible in module '{module_name}'")
        matches = [value for (owner, item_name), value in table.items()
                   if item_name == name and owner != module_name
                   and getattr(value, "exported", False)]
        if len(matches) != 1:
            raise BytecodeRuntimeError(
                f"Imported name '{name}' is missing or ambiguous in bytecode module '{module_name}'"
            )
        return matches[0]

    def _call(self, module_name, function, arguments, depth=0):
        if depth >= self.max_call_depth:
            raise BytecodeRuntimeError("Maximum call depth exceeded")
        if len(arguments) != len(function.parameters):
            raise BytecodeRuntimeError(
                f"Function '{function.name}' expects {len(function.parameters)} argument(s), got {len(arguments)}"
            )
        registers = [None] * len(function.register_names)
        constants = set()
        for slot, value in zip(function.parameter_registers, arguments):
            registers[slot] = value
            constants.add(slot)
        blocks = {block.block_id: block for block in function.blocks}
        current = function.entry_block
        while True:
            block = blocks[current]
            for instruction in block.instructions:
                self._tick()
                self._execute_instruction(module_name, function, instruction, registers, constants, depth)
            self._tick()
            term = block.terminator
            if term.opcode == "jump":
                current = term.targets[0]
            elif term.opcode == "branch":
                condition = registers[term.operands[0]]
                if type(condition) is not bool:
                    raise BytecodeRuntimeError("Branch condition must be bool")
                current = term.targets[0] if condition else term.targets[1]
            elif term.opcode == "iterator_branch":
                iterator = registers[term.operands[0]]
                try:
                    value = next(iterator)
                except StopIteration:
                    current = term.targets[1]
                else:
                    slot = function.register_names.index(term.name)
                    registers[slot] = value
                    constants.add(slot)
                    current = term.targets[0]
            elif term.opcode == "return":
                return None if not term.operands else registers[term.operands[0]]
            elif term.opcode == "unreachable":
                raise BytecodeRuntimeError("Reached an unreachable bytecode block")
            else:
                raise BytecodeRuntimeError(f"Unsupported terminator '{term.opcode}'")

    def _execute_instruction(self, module_name, function, item, registers, constants, depth):
        op = item.opcode
        args = [] if op == "constant" else [registers[index] for index in item.operands]
        try:
            if op == "constant":
                value = item.operands[0]
                if item.type_name in {"i32", "i64", "f32", "f64"}:
                    value = make_numeric(item.type_name, value)
            elif op == "unary":
                value = args[0]
                if item.operator == "-":
                    if not isinstance(value, NumericValue):
                        raise BytecodeRuntimeError("Unary '-' requires a numeric value")
                    value = make_numeric(value.kind, -value.value)
                elif item.operator in {"!", "not"}:
                    if type(value) is not bool:
                        raise BytecodeRuntimeError("Logical negation requires bool")
                    value = not value
                else:
                    raise BytecodeRuntimeError(f"Unknown unary operator '{item.operator}'")
            elif op == "binary":
                value = self._binary(item.operator, args[0], args[1])
            elif op == "cast":
                value = make_numeric(item.name, args[0])
            elif op == "array":
                value = args
            elif op == "record_construct":
                record = self._resolve(module_name, item.name, records=True)
                value = VMRecord(item.name, {field.name: None for field in record.fields})
            elif op == "field_get":
                if not isinstance(args[0], VMRecord) or item.name not in args[0].fields:
                    raise BytecodeRuntimeError(f"Unknown record field '{item.name}'")
                value = args[0].fields[item.name]
            elif op == "index_get":
                index = unwrap(args[1])
                if not isinstance(args[0], (list, str)) or type(index) is not int:
                    raise BytecodeRuntimeError("Indexing requires an array or text and integer index")
                try:
                    value = args[0][index]
                except IndexError:
                    raise BytecodeRuntimeError("Index out of range") from None
            elif op == "iterator_init":
                if not isinstance(args[0], (list, str)):
                    raise BytecodeRuntimeError("for loop requires an array or text")
                value = iter(args[0])
            elif op == "call":
                target = self._resolve(module_name, item.name)
                value = self._call(self._owner(target), target, args, depth + 1)
            elif op == "builtin":
                value = self._builtin(item.name, args)
            elif op == "declare":
                value = args[0]
                if item.constant:
                    constants.add(item.destination)
            elif op == "store":
                if item.destination in constants:
                    raise BytecodeRuntimeError(
                        f"Cannot assign to constant '{function.register_names[item.destination]}'"
                    )
                value = args[0]
            elif op == "store_field":
                if not isinstance(args[0], VMRecord) or item.name not in args[0].fields:
                    raise BytecodeRuntimeError(f"Unknown record field '{item.name}'")
                args[0].fields[item.name] = args[1]
                return
            elif op == "store_index":
                index = unwrap(args[1])
                if not isinstance(args[0], list) or type(index) is not int:
                    raise BytecodeRuntimeError("Indexed assignment requires an array and integer index")
                try:
                    args[0][index] = args[2]
                except IndexError:
                    raise BytecodeRuntimeError("Array index out of range") from None
                return
            else:
                raise BytecodeRuntimeError(f"Unknown bytecode instruction '{op}'")
        except NumericError as exc:
            raise BytecodeRuntimeError(str(exc)) from exc
        except (TypeError, ValueError, ZeroDivisionError) as exc:
            raise BytecodeRuntimeError(str(exc)) from exc

        if item.destination is not None:
            registers[item.destination] = value

    def _owner(self, function):
        for (module_name, _), candidate in self.functions.items():
            if candidate is function:
                return module_name
        raise BytecodeRuntimeError("Function owner not found")

    def _builtin(self, name, arguments):
        if name == "output":
            self.output(" ".join(self._stringify(value) for value in arguments))
            return None
        if name == "range":
            values = [unwrap(value) for value in arguments]
            if not 1 <= len(values) <= 3 or any(type(value) is not int for value in values):
                raise BytecodeRuntimeError("range() expects 1 to 3 integer arguments")
            if len(values) == 1:
                start, stop, step = 0, values[0], 1
            elif len(values) == 2:
                start, stop = values
                step = 1
            else:
                start, stop, step = values
            if step == 0:
                raise BytecodeRuntimeError("range() step cannot be zero")
            result = range(start, stop, step)
            if len(result) > self.max_steps:
                raise BytecodeRuntimeError("range() result exceeds execution limit")
            return [make_numeric("i32", value) for value in result]
        raise BytecodeRuntimeError(f"Unknown builtin '{name}'")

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

    @staticmethod
    def _binary(operator, left, right):
        if operator in {"and", "or"}:
            if type(left) is not bool or type(right) is not bool:
                raise BytecodeRuntimeError(f"Operator '{operator}' requires bool operands")
            return left and right if operator == "and" else left or right
        if operator in {"+", "-", "*", "/", "%"}:
            if isinstance(left, NumericValue) and isinstance(right, NumericValue):
                return numeric_binary(operator, left, right)
            if operator == "+" and isinstance(left, str) and isinstance(right, str):
                return left + right
            raise BytecodeRuntimeError("Arithmetic operands must have matching numeric types")
        a, b = unwrap(left), unwrap(right)
        if operator == "==":
            return type(left) is type(right) and a == b
        if operator == "!=":
            return type(left) is not type(right) or a != b
        if operator == "<":
            return a < b
        if operator == "<=":
            return a <= b
        if operator == ">":
            return a > b
        if operator == ">=":
            return a >= b
        raise BytecodeRuntimeError(f"Unknown binary operator '{operator}'")
