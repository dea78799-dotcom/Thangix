import math

from .bytecode import BytecodeProgram, Instruction
from .compiler import BytecodeCompileError
from .runtime import Environment, RuntimeErrorThangix, ExecutionLimitError, Interpreter


class BytecodeVM:
    def __init__(self, output=print, max_steps=100000):
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps < 0:
            raise ValueError("max_steps must be a non-negative integer")
        self.output = output
        self.max_steps = max_steps
        self.steps = 0
        self.env = Environment()
        self.stack = []

    @staticmethod
    def _truthy(value):
        return value is not None and value is not False and value != 0 and value != ""

    @staticmethod
    def _number(value, operator):
        if type(value) not in (int, float):
            raise RuntimeErrorThangix(f"{operator} requires a number", code="E2002")
        return value

    @classmethod
    def _number_result(cls, value):
        if type(value) is int and value.bit_length() > 4096:
            raise RuntimeErrorThangix("Integer exceeds 4096-bit limit", code="E2007")
        if type(value) is float and not math.isfinite(value):
            raise RuntimeErrorThangix("Numeric result must be finite", code="E2007")
        return value

    @classmethod
    def _binary(cls, left, operator, right):
        if operator == "+":
            if type(left) is str and type(right) is str:
                if len(left) + len(right) > 1_000_000:
                    raise RuntimeErrorThangix("String exceeds 1000000 character limit", code="E2007")
                return left + right
            cls._number(left, operator)
            cls._number(right, operator)
            return cls._number_result(left + right)
        if operator in ("-", "*", "/", "%"):
            cls._number(left, operator)
            cls._number(right, operator)
            if type(left) is int and type(right) is int:
                if max(left.bit_length(), right.bit_length()) > 4096:
                    raise RuntimeErrorThangix("Integer exceeds 4096-bit limit", code="E2007")
                if operator == "*" and left and right and left.bit_length() + right.bit_length() > 4097:
                    raise RuntimeErrorThangix("Integer multiplication exceeds 4096-bit limit", code="E2007")
            if right == 0:
                raise RuntimeErrorThangix("Division or modulo by zero", code="E2003")
            try:
                if operator == "-": result = left - right
                elif operator == "*": result = left * right
                elif operator == "/": result = left / right
                else: result = left % right
            except OverflowError:
                raise RuntimeErrorThangix("Numeric result exceeds supported range", code="E2007") from None
            return cls._number_result(result)
        if operator in ("<", "<=", ">", ">="):
            if type(left) is not type(right) or type(left) not in (int, float, str):
                raise RuntimeErrorThangix(
                    f"Cannot compare {type(left).__name__} and {type(right).__name__}", code="E2002"
                )
            if operator == "<": return left < right
            if operator == "<=": return left <= right
            if operator == ">": return left > right
            return left >= right
        if operator == "==":
            return type(left) is type(right) and left == right
        if operator == "!=":
            return not (type(left) is type(right) and left == right)
        raise RuntimeErrorThangix(f"Unsupported operator '{operator}'", code="E2099")

    @staticmethod
    def _verify(program):
        if type(program) is not BytecodeProgram:
            raise BytecodeCompileError("Expected an exact BytecodeProgram instance")
        if not isinstance(program.instructions, tuple) or not isinstance(program.constants, tuple):
            raise BytecodeCompileError("Malformed bytecode program")
        valid = {
            "CONST", "POP", "DEFINE", "LOAD", "STORE", "NEGATE", "NOT",
            "TO_BOOL", "BINARY", "JUMP", "JUMP_IF_FALSE", "ENTER_SCOPE",
            "EXIT_SCOPE", "UNWIND_SCOPES", "PRINT",
        }
        binary_operators = {"+", "-", "*", "/", "%", "<", "<=", ">", ">=", "==", "!="}
        for index, value in enumerate(program.constants):
            if type(value) not in (type(None), bool, int, float, str):
                raise BytecodeCompileError(f"Invalid constant type at index {index}")
            if type(value) is int and value.bit_length() > 4096:
                raise BytecodeCompileError(f"Integer constant exceeds limit at index {index}")
            if type(value) is float and not math.isfinite(value):
                raise BytecodeCompileError(f"Non-finite float constant at index {index}")
            if type(value) is str and len(value) > 1_000_000:
                raise BytecodeCompileError(f"String constant exceeds limit at index {index}")
        size = len(program.instructions)
        for index, instruction in enumerate(program.instructions):
            if not isinstance(instruction, Instruction):
                raise BytecodeCompileError(f"Invalid opcode at instruction {index}")
            if type(instruction) is not Instruction:
                raise BytecodeCompileError(f"Invalid instruction type at instruction {index}")
            if type(instruction.opcode) is not str or instruction.opcode not in valid:
                raise BytecodeCompileError(f"Invalid opcode at instruction {index}")
            op, arg = instruction.opcode, instruction.operand
            if op in ("JUMP", "JUMP_IF_FALSE"):
                if type(arg) is not int or not 0 <= arg <= size:
                    raise BytecodeCompileError(f"Invalid jump target at instruction {index}")
            elif op == "CONST":
                if type(arg) is not int or not 0 <= arg < len(program.constants):
                    raise BytecodeCompileError(f"Invalid constant index at instruction {index}")
            elif op in ("DEFINE", "LOAD", "STORE"):
                if type(arg) is not str or not arg:
                    raise BytecodeCompileError(f"Invalid variable name at instruction {index}")
            elif op == "BINARY":
                if type(arg) is not str or arg not in binary_operators:
                    raise BytecodeCompileError(f"Invalid binary operator at instruction {index}")
            elif op == "PRINT":
                if type(arg) is not int or arg < 0:
                    raise BytecodeCompileError(f"Invalid print argument count at instruction {index}")
            elif op == "UNWIND_SCOPES":
                if type(arg) is not int or arg < 0:
                    raise BytecodeCompileError(f"Invalid scope unwind depth at instruction {index}")
            elif arg is not None:
                raise BytecodeCompileError(f"Unexpected operand at instruction {index}")
            if instruction.line is not None and (type(instruction.line) is not int or instruction.line < 1):
                raise BytecodeCompileError(f"Invalid source line at instruction {index}")
            if instruction.column is not None and (type(instruction.column) is not int or instruction.column < 1):
                raise BytecodeCompileError(f"Invalid source column at instruction {index}")

        # Verify stack and scope state across every reachable control-flow path.
        states = {0: (0, 0)}
        pending = [0]
        cursor = 0
        while cursor < len(pending):
            index = pending[cursor]
            cursor += 1
            stack_depth, scope_depth = states[index]

            if index == size:
                if scope_depth != 0:
                    raise BytecodeCompileError("Unbalanced scope depth at program exit")
                continue

            instruction = program.instructions[index]
            op, arg = instruction.opcode, instruction.operand

            if op in ("CONST", "LOAD"):
                stack_depth += 1
            elif op in ("POP", "DEFINE", "STORE"):
                if stack_depth < 1:
                    raise BytecodeCompileError(f"Bytecode stack underflow at instruction {index}")
                stack_depth -= 1
            elif op in ("NEGATE", "NOT", "TO_BOOL"):
                if stack_depth < 1:
                    raise BytecodeCompileError(f"Bytecode stack underflow at instruction {index}")
            elif op == "BINARY":
                if stack_depth < 2:
                    raise BytecodeCompileError(f"Bytecode stack underflow at instruction {index}")
                stack_depth -= 1
            elif op == "JUMP_IF_FALSE":
                if stack_depth < 1:
                    raise BytecodeCompileError(f"Bytecode stack underflow at instruction {index}")
                stack_depth -= 1
            elif op == "PRINT":
                if stack_depth < arg:
                    raise BytecodeCompileError(f"Bytecode stack underflow at instruction {index}")
                stack_depth = stack_depth - arg + 1

            if op == "ENTER_SCOPE":
                scope_depth += 1
            elif op == "EXIT_SCOPE":
                if scope_depth < 1:
                    raise BytecodeCompileError(f"Invalid scope exit at instruction {index}")
                scope_depth -= 1
            elif op == "UNWIND_SCOPES":
                if arg > scope_depth:
                    raise BytecodeCompileError(f"Invalid scope unwind at instruction {index}")
                scope_depth -= arg

            if op == "JUMP":
                successors = (arg,)
            elif op == "JUMP_IF_FALSE":
                successors = (arg, index + 1)
            else:
                successors = (index + 1,)

            for successor in successors:
                next_state = (stack_depth, scope_depth)
                previous = states.get(successor)
                if previous is None:
                    states[successor] = next_state
                    pending.append(successor)
                elif previous != next_state:
                    if previous[0] != stack_depth:
                        raise BytecodeCompileError(
                            f"Inconsistent stack depth at control-flow join {successor}"
                        )
                    raise BytecodeCompileError(
                        f"Inconsistent scope depth at control-flow join {successor}"
                    )

    def run(self, program):
        self._verify(program)
        self.steps = 0
        self.stack = []
        self.env = Environment()
        scopes = [self.env]
        ip = 0
        code = program.instructions
        while ip < len(code):
            instruction = code[ip]
            self.steps += 1
            if self.steps > self.max_steps:
                raise ExecutionLimitError("Execution step limit exceeded", code="E2007")
            op, arg = instruction.opcode, instruction.operand
            try:
                if op == "CONST":
                    value = program.constants[arg]
                    if type(value) is str and len(value) > 1_000_000:
                        raise RuntimeErrorThangix("String exceeds 1000000 character limit", code="E2007")
                    if type(value) in (int, float):
                        self._number_result(value)
                    self.stack.append(value)
                elif op == "POP":
                    if not self.stack:
                        raise BytecodeCompileError("Bytecode stack underflow")
                    self.stack.pop()
                elif op == "DEFINE":
                    if not self.stack:
                        raise BytecodeCompileError("Bytecode stack underflow")
                    scopes[-1].define(arg, self.stack.pop())
                elif op == "LOAD":
                    self.stack.append(self.env.get(arg))
                elif op == "STORE":
                    if not self.stack:
                        raise BytecodeCompileError("Bytecode stack underflow")
                    self.env.assign(arg, self.stack.pop())
                elif op == "NEGATE":
                    if not self.stack:
                        raise BytecodeCompileError("Bytecode stack underflow")
                    self.stack.append(self._number_result(-self._number(self.stack.pop(), "Unary '-'")))
                elif op == "NOT":
                    if not self.stack:
                        raise BytecodeCompileError("Bytecode stack underflow")
                    self.stack.append(not self._truthy(self.stack.pop()))
                elif op == "TO_BOOL":
                    if not self.stack:
                        raise BytecodeCompileError("Bytecode stack underflow")
                    self.stack.append(self._truthy(self.stack.pop()))
                elif op == "BINARY":
                    if len(self.stack) < 2:
                        raise BytecodeCompileError("Bytecode stack underflow")
                    right = self.stack.pop()
                    left = self.stack.pop()
                    self.stack.append(self._binary(left, arg, right))
                elif op == "JUMP":
                    ip = arg
                    continue
                elif op == "JUMP_IF_FALSE":
                    if not self.stack:
                        raise BytecodeCompileError("Bytecode stack underflow")
                    if not self._truthy(self.stack.pop()):
                        ip = arg
                        continue
                elif op == "ENTER_SCOPE":
                    child = Environment(self.env)
                    scopes.append(child)
                    self.env = child
                elif op == "EXIT_SCOPE":
                    if len(scopes) <= 1:
                        raise BytecodeCompileError("Cannot exit the root scope")
                    scopes.pop()
                    self.env = scopes[-1]
                elif op == "UNWIND_SCOPES":
                    if type(arg) is not int or arg < 0 or arg >= len(scopes):
                        raise BytecodeCompileError("Invalid scope unwind depth")
                    if arg:
                        del scopes[-arg:]
                        self.env = scopes[-1]
                elif op == "PRINT":
                    count = arg
                    if count > len(self.stack):
                        raise BytecodeCompileError("Bytecode stack underflow")
                    values = self.stack[-count:] if count else []
                    if count:
                        del self.stack[-count:]
                    self.output(" ".join(Interpreter.stringify(value) for value in values))
                    self.stack.append(None)
            except RuntimeErrorThangix as error:
                if instruction.line is not None:
                    error.set_location(instruction.line, instruction.column)
                raise
            ip += 1
        return None
