"""Conservative AST-to-bytecode compiler for the isolated Rust VM v1.

Only statically safe integer/boolean expressions are accepted. Unsupported syntax
must remain on the Python interpreter; this module never silently approximates it.
"""
from dataclasses import dataclass

from . import parser as ast


class CompileError(ValueError):
    """An AST node cannot be represented without changing Thangix semantics."""


@dataclass(frozen=True)
class Instruction:
    opcode: int
    operand: int = 0


@dataclass(frozen=True)
class CompiledExpression:
    instructions: tuple
    result_type: str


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

    def compile(self, expression):
        self._code = []
        result_type = self._emit(expression)
        self._code.append(Instruction(HALT))
        return CompiledExpression(tuple(self._code), result_type)

    def _emit(self, node):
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
