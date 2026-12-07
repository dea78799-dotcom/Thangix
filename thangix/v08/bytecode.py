"""Register-based bytecode lowering and verification for Thangix v0.8."""
from dataclasses import dataclass

from .ir import IRRecord
from .tac import TACFunction, TACInstruction, TACTerminator, TACProject, lower_cfg_project


BYTECODE_VERSION = "0.1.0"


class BytecodeError(Exception):
    """Raised when bytecode cannot be produced or verified."""


@dataclass(frozen=True)
class BCInstruction:
    opcode: str
    destination: int = None
    operands: tuple = ()
    type_name: str = None
    name: str = None
    operator: str = None
    constant: bool = False


@dataclass(frozen=True)
class BCTerminator:
    opcode: str
    operands: tuple = ()
    targets: tuple = ()
    type_name: str = None
    name: str = None


@dataclass(frozen=True)
class BCBlock:
    block_id: int
    instructions: tuple
    terminator: BCTerminator


@dataclass(frozen=True)
class BCFunction:
    name: str
    parameters: tuple
    parameter_registers: tuple
    return_type: str
    entry_block: int
    register_names: tuple
    blocks: tuple
    exported: bool = False
    entry: bool = False


@dataclass(frozen=True)
class BCModule:
    module_name: str
    imports: tuple
    declarations: tuple


@dataclass(frozen=True)
class BytecodeProgram:
    entry_module: str
    modules: tuple


_VALUE_OPS = {
    "constant", "unary", "binary", "call", "builtin", "cast",
    "record_construct", "field_get", "index_get", "array", "iterator_init",
}
_INSTRUCTION_OPS = _VALUE_OPS | {
    "declare", "store", "store_field", "store_index",
}
_TERMINATOR_TARGETS = {
    "jump": 1, "branch": 2, "iterator_branch": 2,
    "return": 0, "unreachable": 0,
}
_REGISTER_ARITY = {
    "unary": 1, "binary": 2, "cast": 1, "field_get": 1,
    "index_get": 2, "declare": 1, "store": 1,
    "store_field": 2, "store_index": 3, "iterator_init": 1,
}


def _register_operands(operands, slots):
    try:
        return tuple(slots[item] for item in operands)
    except KeyError as exc:
        raise BytecodeError(f"Unknown TAC virtual register '{exc.args[0]}'") from None


def lower_function(function):
    """Allocate stable integer registers for one validated TAC function."""
    from .tac import validate_function

    validate_function(function)
    names = []
    seen = set()

    def add(name):
        if name is not None and name not in seen:
            seen.add(name)
            names.append(name)

    for parameter in function.parameters:
        add(parameter.name)
    for block in function.blocks:
        for instruction in block.instructions:
            add(instruction.destination)
            if instruction.opcode != "constant":
                for operand in instruction.operands:
                    add(operand)
        for operand in block.terminator.operands:
            add(operand)
        if block.terminator.opcode == "iterator_branch":
            add(block.terminator.name)

    slots = {name: index for index, name in enumerate(names)}
    blocks = []
    for block in function.blocks:
        instructions = []
        for item in block.instructions:
            destination = slots.get(item.destination)
            if item.opcode == "constant":
                operands = item.operands
            else:
                operands = _register_operands(item.operands, slots)
            instructions.append(BCInstruction(
                item.opcode, destination, operands, item.type_name,
                item.name, item.operator, item.constant,
            ))
        term = block.terminator
        terminator = BCTerminator(
            term.opcode,
            _register_operands(term.operands, slots),
            term.targets,
            term.type_name,
            term.name,
        )
        blocks.append(BCBlock(block.block_id, tuple(instructions), terminator))

    result = BCFunction(
        function.name,
        function.parameters,
        tuple(slots[item.name] for item in function.parameters),
        function.return_type,
        function.entry_block,
        tuple(names),
        tuple(blocks),
        function.exported,
        function.entry,
    )
    verify_function(result)
    return result


def lower_project(project):
    """Lower a CFG project through TAC into verified register bytecode."""
    if not isinstance(project, TACProject):
        project = lower_cfg_project(project)
    modules = []
    for module in project.modules:
        declarations = []
        for declaration in module.declarations:
            if isinstance(declaration, TACFunction):
                declarations.append(lower_function(declaration))
            elif isinstance(declaration, IRRecord):
                declarations.append(declaration)
            else:
                raise BytecodeError(
                    f"Unsupported TAC declaration '{type(declaration).__name__}'"
                )
        modules.append(BCModule(
            module.module_name, module.imports, tuple(declarations)
        ))
    result = BytecodeProgram(project.entry_module, tuple(modules))
    verify_program(result)
    return result


def verify_function(function):
    """Check register bounds, instruction shapes, block edges and returns."""
    count = len(function.register_names)
    if len(function.parameter_registers) != len(function.parameters):
        raise BytecodeError("Parameter/register count mismatch")
    if any(not isinstance(slot, int) or not 0 <= slot < count
           for slot in function.parameter_registers):
        raise BytecodeError("Parameter register is out of range")
    if len(set(function.parameter_registers)) != len(function.parameter_registers):
        raise BytecodeError("Parameter registers must be unique")

    block_ids = [block.block_id for block in function.blocks]
    if len(block_ids) != len(set(block_ids)):
        raise BytecodeError("Basic block IDs must be unique")
    known_blocks = set(block_ids)
    if function.entry_block not in known_blocks:
        raise BytecodeError("Entry block does not exist")

    def check_register(slot):
        if type(slot) is not int or not 0 <= slot < count:
            raise BytecodeError(f"Invalid register index '{slot}'")

    for block in function.blocks:
        for instruction in block.instructions:
            if instruction.opcode not in _INSTRUCTION_OPS:
                raise BytecodeError(f"Unknown bytecode instruction '{instruction.opcode}'")
            for operand in instruction.operands:
                if instruction.opcode != "constant":
                    check_register(operand)
            if instruction.opcode == "constant":
                if instruction.destination is None or len(instruction.operands) != 1:
                    raise BytecodeError("CONST requires a destination and one literal")
            else:
                expected = _REGISTER_ARITY.get(instruction.opcode)
                if expected is not None and len(instruction.operands) != expected:
                    raise BytecodeError(
                        f"Instruction '{instruction.opcode}' has an invalid operand count"
                    )
            needs_destination = (
                instruction.opcode in _VALUE_OPS
                and instruction.type_name != "void"
            ) or instruction.opcode in {"declare", "store"}
            if needs_destination and instruction.destination is None:
                raise BytecodeError(
                    f"Instruction '{instruction.opcode}' requires a destination"
                )
            if instruction.destination is not None:
                check_register(instruction.destination)
            if instruction.opcode in {"store_field", "store_index"} and instruction.destination is not None:
                raise BytecodeError(f"{instruction.opcode} cannot have a destination")

        term = block.terminator
        if term is None or term.opcode not in _TERMINATOR_TARGETS:
            raise BytecodeError(f"Invalid terminator in block {block.block_id}")
        if len(term.targets) != _TERMINATOR_TARGETS[term.opcode]:
            raise BytecodeError("Terminator has an invalid target count")
        if any(target not in known_blocks for target in term.targets):
            raise BytecodeError("Terminator targets a missing block")
        for operand in term.operands:
            check_register(operand)
        if term.opcode in {"branch", "iterator_branch"} and len(term.operands) != 1:
            raise BytecodeError("Conditional terminator requires one register")
        if term.opcode == "branch" and term.type_name != "bool":
            raise BytecodeError("Branch requires a bool condition")
        if term.opcode == "return":
            if function.return_type == "void" and term.operands:
                raise BytecodeError("Void function cannot return a value")
            if function.return_type != "void" and (
                len(term.operands) != 1 or term.type_name != function.return_type
            ):
                raise BytecodeError(f"Return must produce {function.return_type}")
    return function


def compile_project(graph):
    """Compile a checked module graph into verified register bytecode."""
    from .cfg import lower_project as lower_cfg_project
    from .ir import lower_module_graph
    from .tac import lower_cfg_project as lower_cfg_project_tac

    typed_ir = lower_module_graph(graph)
    cfg = lower_cfg_project(typed_ir)
    tac = lower_cfg_project_tac(cfg)
    return lower_project(tac)


def verify_program(program):
    """Verify every function and ensure one valid entry point exists."""
    entries = []
    for module in program.modules:
        for declaration in module.declarations:
            if isinstance(declaration, BCFunction):
                verify_function(declaration)
                if declaration.entry:
                    entries.append((module.module_name, declaration))
    if program.entry_module not in {module.module_name for module in program.modules}:
        raise BytecodeError("Entry module does not exist")
    if len(entries) != 1 or entries[0][0] != program.entry_module:
        raise BytecodeError("Program must contain exactly one entry function in its entry module")
    if entries[0][1].parameters or entries[0][1].return_type != "void":
        raise BytecodeError("Entry function must have no parameters and return void")
    return program
