"""Control-flow graph lowering for the typed Thangix v0.8 IR.

This module converts the immutable typed tree into explicit basic blocks.
It is a structural IR only: it is not executable bytecode or SSA.
"""
from dataclasses import dataclass

from .ir import IRFunction, IRRecord, IRProject


CFG_VERSION = "0.1.0"


class CFGLoweringError(Exception):
    """Raised when typed IR cannot be lowered to a valid CFG."""


class CFGValidationError(Exception):
    """Raised when a control-flow graph violates its structural invariants."""


@dataclass(frozen=True)
class CFGInstruction:
    opcode: str
    operands: tuple = ()
    name: str = None
    type_name: str = None
    constant: bool = False


@dataclass(frozen=True)
class CFGTerminator:
    opcode: str
    operands: tuple = ()
    targets: tuple = ()
    name: str = None
    type_name: str = None


@dataclass(frozen=True)
class BasicBlock:
    block_id: int
    instructions: tuple
    terminator: CFGTerminator


@dataclass(frozen=True)
class ControlFlowGraph:
    entry_block: int
    blocks: tuple


@dataclass(frozen=True)
class CFGFunction:
    name: str
    parameters: tuple
    return_type: str
    cfg: ControlFlowGraph
    exported: bool = False
    entry: bool = False


@dataclass(frozen=True)
class CFGModule:
    module_name: str
    imports: tuple
    declarations: tuple


@dataclass(frozen=True)
class CFGProject:
    entry_module: str
    modules: tuple


class _FunctionBuilder:
    def __init__(self, function):
        self.function = function
        self.blocks = []
        self.current = self.new_block()
        self.loop_stack = []

    def new_block(self):
        block_id = len(self.blocks)
        self.blocks.append({"instructions": [], "terminator": None})
        return block_id

    def emit(self, instruction):
        if self.current is None:
            return
        block = self.blocks[self.current]
        if block["terminator"] is not None:
            raise CFGLoweringError("Cannot append an instruction after a terminator")
        block["instructions"].append(instruction)

    def terminate(self, terminator):
        if self.current is None:
            return
        block = self.blocks[self.current]
        if block["terminator"] is not None:
            raise CFGLoweringError("Basic block already has a terminator")
        block["terminator"] = terminator

    def jump(self, target):
        self.terminate(CFGTerminator("jump", targets=(target,)))

    def lower_block(self, block):
        for statement in block.statements:
            if self.current is None:
                break
            self.lower_statement(statement)

    def lower_statement(self, statement):
        opcode = statement.opcode
        if opcode in {"declare", "assign", "evaluate"}:
            self.emit(CFGInstruction(
                opcode, statement.operands, statement.name,
                statement.type_name, statement.constant,
            ))
            return
        if opcode == "if":
            self.lower_if(statement)
            return
        if opcode == "while":
            self.lower_while(statement)
            return
        if opcode == "for":
            self.lower_for(statement)
            return
        if opcode == "return":
            self.terminate(CFGTerminator("return", statement.operands))
            self.current = None
            return
        if opcode == "break":
            if not self.loop_stack:
                raise CFGLoweringError("'break' has no enclosing loop")
            self.jump(self.loop_stack[-1][0])
            self.current = None
            return
        if opcode == "continue":
            if not self.loop_stack:
                raise CFGLoweringError("'continue' has no enclosing loop")
            self.jump(self.loop_stack[-1][1])
            self.current = None
            return
        raise CFGLoweringError(f"Unsupported typed IR statement '{opcode}'")

    def lower_if(self, statement):
        condition, then_body, *else_body = statement.operands
        then_id = self.new_block()
        merge_id = self.new_block()
        else_id = self.new_block() if else_body else merge_id
        self.terminate(CFGTerminator(
            "branch", (condition,), (then_id, else_id)
        ))

        self.current = then_id
        self.lower_block(then_body)
        then_reaches_merge = self.current is not None
        if then_reaches_merge:
            self.jump(merge_id)

        else_reaches_merge = False
        if else_body:
            self.current = else_id
            self.lower_block(else_body[0])
            else_reaches_merge = self.current is not None
            if else_reaches_merge:
                self.jump(merge_id)
        else:
            else_reaches_merge = True

        if then_reaches_merge or else_reaches_merge:
            self.current = merge_id
        else:
            self.blocks[merge_id]["terminator"] = CFGTerminator("unreachable")
            self.current = None

    def lower_while(self, statement):
        condition, body = statement.operands
        header_id = self.new_block()
        body_id = self.new_block()
        exit_id = self.new_block()
        self.jump(header_id)

        self.current = header_id
        self.terminate(CFGTerminator(
            "branch", (condition,), (body_id, exit_id)
        ))

        self.current = body_id
        self.loop_stack.append((exit_id, header_id))
        self.lower_block(body)
        self.loop_stack.pop()
        if self.current is not None:
            self.jump(header_id)
        self.current = exit_id

    def lower_for(self, statement):
        iterable, body = statement.operands
        self.emit(CFGInstruction(
            "for_iter_init", (iterable,), statement.name, statement.type_name, True
        ))
        header_id = self.new_block()
        body_id = self.new_block()
        exit_id = self.new_block()
        self.jump(header_id)

        self.current = header_id
        self.terminate(CFGTerminator(
            "for_iter_next", targets=(body_id, exit_id),
            name=statement.name, type_name=statement.type_name,
        ))

        self.current = body_id
        self.loop_stack.append((exit_id, header_id))
        self.lower_block(body)
        self.loop_stack.pop()
        if self.current is not None:
            self.jump(header_id)
        self.current = exit_id

    def build(self):
        self.lower_block(self.function.body)
        if self.current is not None:
            if self.function.return_type != "void":
                raise CFGLoweringError(
                    f"Non-void function '{self.function.name}' has a fallthrough block"
                )
            self.terminate(CFGTerminator("return"))
        blocks = tuple(
            BasicBlock(index, tuple(block["instructions"]), block["terminator"])
            for index, block in enumerate(self.blocks)
        )
        result = CFGFunction(
            self.function.name, self.function.parameters,
            self.function.return_type,
            ControlFlowGraph(0, blocks),
            self.function.exported, self.function.entry,
        )
        validate_function(result)
        return result


def validate_function(function):
    """Validate block identity, terminators, targets, and return types."""
    cfg = function.cfg
    block_ids = [block.block_id for block in cfg.blocks]
    if len(block_ids) != len(set(block_ids)):
        raise CFGValidationError("Basic block IDs must be unique")
    known_ids = set(block_ids)
    if cfg.entry_block not in known_ids:
        raise CFGValidationError("Entry block does not exist")

    for block in cfg.blocks:
        term = block.terminator
        if term is None:
            raise CFGValidationError(f"Basic block {block.block_id} has no terminator")
        expected_targets = {
            "jump": 1,
            "branch": 2,
            "for_iter_next": 2,
            "return": 0,
            "unreachable": 0,
        }
        if term.opcode not in expected_targets:
            raise CFGValidationError(f"Unknown terminator '{term.opcode}'")
        if len(term.targets) != expected_targets[term.opcode]:
            raise CFGValidationError(
                f"Terminator '{term.opcode}' has an invalid target count"
            )
        if any(target not in known_ids for target in term.targets):
            raise CFGValidationError(
                f"Basic block {block.block_id} targets a missing block"
            )
        if term.opcode == "branch":
            if len(term.operands) != 1 or term.operands[0].type_name != "bool":
                raise CFGValidationError("Branch terminator requires one bool condition")
        if term.opcode == "return":
            if function.return_type == "void":
                if term.operands:
                    raise CFGValidationError("Void function cannot return a value")
            elif (
                len(term.operands) != 1
                or term.operands[0].type_name != function.return_type
            ):
                raise CFGValidationError(
                    f"Return terminator must return {function.return_type}"
                )
    return function


def lower_function(function):
    """Lower one typed IR function and validate the resulting CFG."""
    return _FunctionBuilder(function).build()


def lower_project(project):
    """Lower all functions in a typed IR project, preserving module order."""
    modules = []
    for module in project.modules:
        declarations = []
        for declaration in module.declarations:
            if isinstance(declaration, IRFunction):
                declarations.append(lower_function(declaration))
            elif isinstance(declaration, IRRecord):
                declarations.append(declaration)
            else:
                raise CFGLoweringError(
                    f"Unsupported IR declaration '{type(declaration).__name__}'"
                )
        modules.append(CFGModule(
            module.module_name, module.imports, tuple(declarations)
        ))
    result = CFGProject(project.entry_module, tuple(modules))
    return result
