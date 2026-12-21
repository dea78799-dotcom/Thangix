"""Conservative AST-to-bytecode compiler for the isolated Rust VM v1.

Only statically safe integer/boolean expressions are accepted. Unsupported syntax
must remain on the Python interpreter; this module never silently approximates it.
"""
from dataclasses import dataclass

from . import parser as ast
from .native_bytecode import LOAD_LOCAL, STORE_LOCAL, POP, MAX_LOCALS


class CompileError(ValueError):
    """An AST node cannot be represented without changing Thangix semantics."""


@dataclass(frozen=True)
class Instruction:
    opcode: int
    operand: int = 0


@dataclass(frozen=True)
class CompiledExpression:
    instructions: tuple
    result_type: str | None
    local_count: int = 0


# Values match native/thangix-core/src/vm.rs exactly.
CONST_INT = 0x01
CONST_BOOL = 0x02
ADD = 0x10
SUB = 0x11
MUL = 0x12
NEG = 0x15
NOT = 0x16
EQUAL = 0x20
LESS = 0x21
LESS_EQUAL = 0x22
GREATER = 0x23
GREATER_EQUAL = 0x24
JUMP = 0x30
JUMP_IF_FALSE = 0x31
HALT = 0xFF

I64_MIN = -(1 << 63)
I64_MAX = (1 << 63) - 1
I64_MIN_MAGNITUDE = 1 << 63


class AstBytecodeCompiler:
    """Compile one expression into the Rust VM's v1 instruction representation."""

    def __init__(self):
        self._code = []
        self._locals = {}

    def compile(self, expression):
        self._code = []
        self._locals = {}
        result_type = self._emit(expression)
        self._code.append(Instruction(HALT))
        return CompiledExpression(tuple(self._code), result_type, 0)

    def compile_program(self, program):
        self._code = []
        self._locals = {}
        if not isinstance(program, ast.Block) or not program.statements:
            raise CompileError("Native v1 requires at least one supported statement")

        result_type = None
        for index, located in enumerate(program.statements):
            statement = located.statement if isinstance(located, ast.Located) else located
            is_last = index == len(program.statements) - 1

            if isinstance(statement, ast.Let):
                value_type = self._emit(statement.initializer)
                local = self._locals.get(statement.name)
                if local is None:
                    if len(self._locals) >= MAX_LOCALS:
                        raise CompileError("Native v1 local variable limit exceeded")
                    local = (len(self._locals), value_type)
                    self._locals[statement.name] = local
                elif local[1] != value_type:
                    raise CompileError(f"Native v1 does not support changing the type of '{statement.name}'")
                self._code.append(Instruction(STORE_LOCAL, local[0]))
                result_type = None
                continue

            if isinstance(statement, ast.Assign):
                local = self._locals.get(statement.name)
                if local is None:
                    raise CompileError(f"Assignment to undefined native local '{statement.name}'")
                value_type = self._emit(statement.value)
                if value_type != local[1]:
                    raise CompileError(f"Native v1 assignment changes the type of '{statement.name}'")
                self._code.append(Instruction(STORE_LOCAL, local[0]))
                result_type = None
                continue

            if isinstance(statement, ast.ExpressionStatement):
                result_type = self._emit(statement.expression)
                if not is_last:
                    self._code.append(Instruction(POP))
                continue

            if isinstance(statement, (ast.If, ast.While)):
                self._emit_statement(statement)
                result_type = None
                continue

            raise CompileError(f"Unsupported native statement: {type(statement).__name__}")

        self._code.append(Instruction(HALT))
        return CompiledExpression(tuple(self._code), result_type, len(self._locals))

    def _emit_statement(self, statement):
        if isinstance(statement, ast.If):
            condition_type = self._emit(statement.condition)
            if condition_type != "bool":
                raise CompileError("Native if condition must be boolean")
            branch_index = len(self._code)
            self._code.append(Instruction(JUMP_IF_FALSE, 0))
            self._emit_block(statement.then_branch)
            if statement.else_branch is None:
                self._code[branch_index] = Instruction(JUMP_IF_FALSE, len(self._code))
                return
            end_jump = len(self._code)
            self._code.append(Instruction(JUMP, 0))
            else_target = len(self._code)
            self._emit_block(statement.else_branch)
            end_target = len(self._code)
            self._code[branch_index] = Instruction(JUMP_IF_FALSE, else_target)
            self._code[end_jump] = Instruction(JUMP, end_target)
            return

        if isinstance(statement, ast.While):
            loop_start = len(self._code)
            condition_type = self._emit(statement.condition)
            if condition_type != "bool":
                raise CompileError("Native while condition must be boolean")
            exit_jump = len(self._code)
            self._code.append(Instruction(JUMP_IF_FALSE, 0))
            self._emit_block(statement.body)
            self._code.append(Instruction(JUMP, loop_start))
            self._code[exit_jump] = Instruction(JUMP_IF_FALSE, len(self._code))
            return

        raise CompileError(f"Unsupported native statement: {type(statement).__name__}")

    def _emit_block(self, block):
        for located in block.statements:
            statement = located.statement if isinstance(located, ast.Located) else located
            if isinstance(statement, ast.Assign):
                local = self._locals.get(statement.name)
                if local is None:
                    raise CompileError(f"Assignment to undefined native local '{statement.name}'")
                value_type = self._emit(statement.value)
                if value_type != local[1]:
                    raise CompileError(f"Native v1 assignment changes the type of '{statement.name}'")
                self._code.append(Instruction(STORE_LOCAL, local[0]))
            elif isinstance(statement, ast.ExpressionStatement):
                self._emit(statement.expression)
                self._code.append(Instruction(POP))
            elif isinstance(statement, (ast.If, ast.While)):
                self._emit_statement(statement)
            elif isinstance(statement, ast.Let):
                raise CompileError("Native v1 does not support local declarations inside control-flow blocks")
            else:
                raise CompileError(f"Unsupported native statement in control-flow block: {type(statement).__name__}")

    def _emit(self, node):
        if isinstance(node, ast.Variable):
            local = self._locals.get(node.name)
            if local is None:
                raise CompileError(f"Undefined native local '{node.name}'")
            self._code.append(Instruction(LOAD_LOCAL, local[0]))
            return local[1]

        if isinstance(node, ast.Literal):
            if type(node.value) is bool:
                self._code.append(Instruction(CONST_BOOL, int(node.value)))
                return "bool"
            if type(node.value) is int:
                if not I64_MIN <= node.value <= I64_MAX:
                    raise CompileError("Integer literal is outside the Rust VM i64 range")
                self._code.append(Instruction(CONST_INT, node.value))
                return "int"
            raise CompileError(f"Unsupported literal type: {type(node.value).__name__}")

        if isinstance(node, ast.Unary):
            if (
                node.operator == "-"
                and isinstance(node.right, ast.Literal)
                and type(node.right.value) is int
                and node.right.value == I64_MIN_MAGNITUDE
            ):
                self._code.append(Instruction(CONST_INT, I64_MIN))
                return "int"

            operand_type = self._emit(node.right)
            if node.operator == "-" and operand_type == "int":
                self._code.append(Instruction(NEG))
                return "int"
            if node.operator == "!" and operand_type == "bool":
                self._code.append(Instruction(NOT))
                return "bool"
            raise CompileError(f"Unsupported unary operation: {node.operator} on {operand_type}")

        if isinstance(node, ast.Binary):
            if node.operator in ("and", "or"):
                return self._emit_logical(node)

            left_type = self._emit(node.left)
            right_type = self._emit(node.right)

            arithmetic = {"+": ADD, "-": SUB, "*": MUL}
            comparisons = {
                "<": LESS,
                "<=": LESS_EQUAL,
                ">": GREATER,
                ">=": GREATER_EQUAL,
            }
            if node.operator in arithmetic and left_type == right_type == "int":
                self._code.append(Instruction(arithmetic[node.operator]))
                return "int"
            if node.operator in comparisons and left_type == right_type == "int":
                self._code.append(Instruction(comparisons[node.operator]))
                return "bool"
            if node.operator in ("==", "!=") and left_type == right_type:
                self._code.append(Instruction(EQUAL))
                if node.operator == "!=":
                    self._code.append(Instruction(NOT))
                return "bool"
            raise CompileError(
                f"Unsupported binary operation: {left_type} {node.operator} {right_type}"
            )

        raise CompileError(f"Unsupported AST node: {type(node).__name__}")

    def _emit_logical(self, node):
        left_type = self._emit(node.left)
        if left_type != "bool":
            raise CompileError(f"Logical {node.operator} requires boolean operands")

        branch_index = len(self._code)
        self._code.append(Instruction(JUMP_IF_FALSE, 0))

        if node.operator == "and":
            right_type = self._emit(node.right)
            if right_type != "bool":
                raise CompileError("Logical and requires boolean operands")
            end_jump = len(self._code)
            self._code.append(Instruction(JUMP, 0))
            false_target = len(self._code)
            self._code.append(Instruction(CONST_BOOL, 0))
            end_target = len(self._code)
            self._code[branch_index] = Instruction(JUMP_IF_FALSE, false_target)
            self._code[end_jump] = Instruction(JUMP, end_target)
            return "bool"

        if node.operator == "or":
            self._code.append(Instruction(CONST_BOOL, 1))
            end_jump = len(self._code)
            self._code.append(Instruction(JUMP, 0))
            right_target = len(self._code)
            right_type = self._emit(node.right)
            if right_type != "bool":
                raise CompileError("Logical or requires boolean operands")
            end_target = len(self._code)
            self._code[branch_index] = Instruction(JUMP_IF_FALSE, right_target)
            self._code[end_jump] = Instruction(JUMP, end_target)
            return "bool"

        raise CompileError(f"Unsupported logical operator: {node.operator}")


def compile_expression(expression):
    return AstBytecodeCompiler().compile(expression)


def compile_program(program):
    return AstBytecodeCompiler().compile_program(program)
