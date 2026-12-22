from . import parser as ast
from .bytecode import BytecodeProgram, Instruction


class BytecodeCompileError(Exception):
    """Raised when a source program is outside the supported VM subset."""


class BytecodeCompiler:
    def __init__(self):
        self.instructions = []
        self.constants = []
        self.location = None
        self.loop_stack = []
        self.scope_depth = 0

    def compile(self, program):
        self.instructions = []
        self.constants = []
        self.location = None
        self.loop_stack = []
        self.scope_depth = 0
        if not isinstance(program, ast.Block):
            raise BytecodeCompileError("Expected a parsed program")
        for statement in program.statements:
            self._statement(statement)
        return BytecodeProgram(tuple(self.instructions), tuple(self.constants))

    def _emit(self, opcode, operand=None):
        line, column = self.location if self.location is not None else (None, None)
        self.instructions.append(Instruction(opcode, operand, line, column))
        return len(self.instructions) - 1

    def _patch(self, index, target):
        old = self.instructions[index]
        self.instructions[index] = Instruction(old.opcode, target, old.line, old.column)

    def _constant(self, value):
        index = len(self.constants)
        self.constants.append(value)
        self._emit("CONST", index)

    def _enter_scope(self):
        self._emit("ENTER_SCOPE")
        self.scope_depth += 1

    def _exit_scope(self):
        self._emit("EXIT_SCOPE")
        self.scope_depth -= 1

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
            for statement in node.statements:
                self._statement(statement)
        elif isinstance(node, ast.Let):
            self._expression(node.initializer)
            self._emit("DEFINE", node.name)
        elif isinstance(node, ast.Assign):
            self._expression(node.value)
            self._emit("STORE", node.name)
        elif isinstance(node, ast.ExpressionStatement):
            self._expression(node.expression)
            self._emit("POP")
        elif isinstance(node, ast.If):
            self._expression(node.condition)
            false_jump = self._emit("JUMP_IF_FALSE", None)
            self._enter_scope()
            self._statement(node.then_branch)
            self._exit_scope()
            if node.else_branch is not None:
                end_jump = self._emit("JUMP", None)
                self._patch(false_jump, len(self.instructions))
                self._enter_scope()
                self._statement(node.else_branch)
                self._exit_scope()
                self._patch(end_jump, len(self.instructions))
            else:
                self._patch(false_jump, len(self.instructions))
        elif isinstance(node, ast.While):
            loop_start = len(self.instructions)
            self._expression(node.condition)
            exit_jump = self._emit("JUMP_IF_FALSE", None)
            loop = {"breaks": [], "continues": [], "scope_depth": self.scope_depth}
            self._enter_scope()
            self.loop_stack.append(loop)
            self._statement(node.body)
            self.loop_stack.pop()
            self._exit_scope()
            self._emit("JUMP", loop_start)
            loop_end = len(self.instructions)
            self._patch(exit_jump, loop_end)
            for jump in loop["breaks"]:
                self._patch(jump, loop_end)
            for jump in loop["continues"]:
                self._patch(jump, loop_start)
        elif isinstance(node, ast.Break):
            if not self.loop_stack:
                raise BytecodeCompileError("'break' can only be used inside a loop")
            self._emit("UNWIND_SCOPES", self.scope_depth - self.loop_stack[-1]["scope_depth"])
            self.loop_stack[-1]["breaks"].append(self._emit("JUMP", None))
        elif isinstance(node, ast.Continue):
            if not self.loop_stack:
                raise BytecodeCompileError("'continue' can only be used inside a loop")
            self._emit("UNWIND_SCOPES", self.scope_depth - self.loop_stack[-1]["scope_depth"])
            self.loop_stack[-1]["continues"].append(self._emit("JUMP", None))
        else:
            raise BytecodeCompileError(
                f"Unsupported statement for Bytecode VM v0.1: {type(node).__name__}"
            )

    def _expression(self, node):
        if isinstance(node, ast.Literal):
            self._constant(node.value)
        elif isinstance(node, ast.Variable):
            self._emit("LOAD", node.name)
        elif isinstance(node, ast.Unary):
            self._expression(node.right)
            self._emit("NEGATE" if node.operator == "-" else "NOT")
        elif isinstance(node, ast.Binary):
            if node.operator == "and":
                self._expression(node.left)
                self._emit("TO_BOOL")
                false_jump = self._emit("JUMP_IF_FALSE", None)
                self._expression(node.right)
                self._emit("TO_BOOL")
                end_jump = self._emit("JUMP", None)
                self._patch(false_jump, len(self.instructions))
                self._constant(False)
                self._patch(end_jump, len(self.instructions))
            elif node.operator == "or":
                self._expression(node.left)
                self._emit("TO_BOOL")
                right_jump = self._emit("JUMP_IF_FALSE", None)
                self._constant(True)
                end_jump = self._emit("JUMP", None)
                self._patch(right_jump, len(self.instructions))
                self._expression(node.right)
                self._emit("TO_BOOL")
                self._patch(end_jump, len(self.instructions))
            else:
                self._expression(node.left)
                self._expression(node.right)
                self._emit("BINARY", node.operator)
        elif isinstance(node, ast.Call) and node.name == "print":
            for argument in node.arguments:
                self._expression(argument)
            self._emit("PRINT", len(node.arguments))
        else:
            raise BytecodeCompileError(
                f"Unsupported expression for Bytecode VM v0.1: {type(node).__name__}"
            )
