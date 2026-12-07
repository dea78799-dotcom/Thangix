"""Three-address-code lowering for Thangix v0.8 control-flow graphs.

TAC materializes expression trees into typed temporaries. It is a static
intermediate representation, not executable bytecode.
"""
from dataclasses import dataclass

from .cfg import CFGProject, CFGFunction
from .ir import IRExpression, IRRecord


TAC_VERSION = "0.1.0"


class TACLoweringError(Exception):
    """Raised when a CFG cannot be represented as three-address code."""


class TACValidationError(Exception):
    """Raised when TAC violates its structural invariants."""


@dataclass(frozen=True)
class TACInstruction:
    opcode: str
    destination: str = None
    operands: tuple = ()
    type_name: str = None
    name: str = None
    operator: str = None
    constant: bool = False


@dataclass(frozen=True)
class TACTerminator:
    opcode: str
    operands: tuple = ()
    targets: tuple = ()
    type_name: str = None
    name: str = None


@dataclass(frozen=True)
class TACBlock:
    block_id: int
    instructions: tuple
    terminator: TACTerminator


@dataclass(frozen=True)
class TACFunction:
    name: str
    parameters: tuple
    return_type: str
    entry_block: int
    blocks: tuple
    exported: bool = False
    entry: bool = False


@dataclass(frozen=True)
class TACModule:
    module_name: str
    imports: tuple
    declarations: tuple


@dataclass(frozen=True)
class TACProject:
    entry_module: str
    modules: tuple


class _FunctionLowerer:
    def __init__(self, function):
        self.function = function
        self.next_temporary = 0
        self.iterator_slots = {}

    def temporary(self):
        result = f"%{self.next_temporary}"
        self.next_temporary += 1
        return result

    def emit_expression(self, expression, output):
        if not isinstance(expression, IRExpression):
            raise TACLoweringError("Expected a typed IR expression")

        opcode = expression.opcode
        if opcode == "name":
            return expression.name

        operands = tuple(
            self.emit_expression(item, output) for item in expression.operands
        )
        destination = None if expression.type_name == "void" else self.temporary()

        if opcode == "constant":
            instruction = TACInstruction(
                "constant", destination, (expression.value,), expression.type_name,
            )
        elif opcode == "unary":
            instruction = TACInstruction(
                "unary", destination, operands, expression.type_name,
                operator=expression.operator,
            )
        elif opcode == "binary":
            instruction = TACInstruction(
                "binary", destination, operands, expression.type_name,
                operator=expression.operator,
            )
        elif opcode in {"call", "builtin", "cast", "record_construct"}:
            instruction = TACInstruction(
                opcode, destination, operands, expression.type_name,
                name=expression.name,
            )
        elif opcode == "field_get":
            instruction = TACInstruction(
                "field_get", destination, operands, expression.type_name,
                name=expression.name,
            )
        elif opcode == "index_get":
            instruction = TACInstruction(
                "index_get", destination, operands, expression.type_name,
            )
        elif opcode == "array":
            instruction = TACInstruction(
                "array", destination, operands, expression.type_name,
            )
        else:
            raise TACLoweringError(f"Unsupported expression opcode '{opcode}'")

        output.append(instruction)
        return destination

    def lower_assignment(self, statement, output):
        target, value = statement.operands
        if target.opcode == "name":
            result = self.emit_expression(value, output)
            output.append(TACInstruction(
                "store", target.name, (result,), target.type_name,
            ))
            return
        if target.opcode == "field_get":
            base = self.emit_expression(target.operands[0], output)
            result = self.emit_expression(value, output)
            output.append(TACInstruction(
                "store_field", None, (base, result), target.type_name,
                name=target.name,
            ))
            return
        if target.opcode == "index_get":
            base = self.emit_expression(target.operands[0], output)
            index = self.emit_expression(target.operands[1], output)
            result = self.emit_expression(value, output)
            output.append(TACInstruction(
                "store_index", None, (base, index, result), target.type_name,
            ))
            return
        raise TACLoweringError(
            f"Unsupported assignment target '{target.opcode}'"
        )

    def lower_block_instruction(self, instruction, output):
        if instruction.opcode == "declare":
            value = self.emit_expression(instruction.operands[0], output)
            output.append(TACInstruction(
                "declare", instruction.name, (value,), instruction.type_name,
                constant=instruction.constant,
            ))
            return
        if instruction.opcode == "assign":
            self.lower_assignment(instruction, output)
            return
        if instruction.opcode == "evaluate":
            self.emit_expression(instruction.operands[0], output)
            return
        if instruction.opcode == "for_iter_init":
            iterable = self.emit_expression(instruction.operands[0], output)
            iterator = self.temporary()
            self.iterator_slots[instruction.name] = iterator
            output.append(TACInstruction(
                "iterator_init", iterator, (iterable,), instruction.type_name,
                name=instruction.name, constant=True,
            ))
            return
        raise TACLoweringError(
            f"Unsupported CFG instruction '{instruction.opcode}'"
        )

    def lower_terminator(self, terminator, output):
        if terminator.opcode == "branch":
            condition = self.emit_expression(terminator.operands[0], output)
            return TACTerminator("branch", (condition,), terminator.targets, "bool")
        if terminator.opcode == "return":
            if not terminator.operands:
                return TACTerminator("return")
            value = self.emit_expression(terminator.operands[0], output)
            return TACTerminator(
                "return", (value,), type_name=terminator.operands[0].type_name
            )
        if terminator.opcode == "jump":
            return TACTerminator("jump", targets=terminator.targets)
        if terminator.opcode == "unreachable":
            return TACTerminator("unreachable")
        if terminator.opcode == "for_iter_next":
            iterator = self.iterator_slots.get(terminator.name)
            if iterator is None:
                raise TACLoweringError(
                    f"Missing iterator state for loop variable '{terminator.name}'"
                )
            return TACTerminator(
                "iterator_branch", (iterator,), terminator.targets,
                type_name=terminator.type_name, name=terminator.name,
            )
        raise TACLoweringError(
            f"Unsupported CFG terminator '{terminator.opcode}'"
        )

    def lower(self):
        blocks = []
        for block in self.function.cfg.blocks:
            instructions = []
            for instruction in block.instructions:
                self.lower_block_instruction(instruction, instructions)
            terminator = self.lower_terminator(block.terminator, instructions)
            blocks.append(TACBlock(
                block.block_id, tuple(instructions), terminator
            ))
        result = TACFunction(
            self.function.name, self.function.parameters,
            self.function.return_type, self.function.cfg.entry_block,
            tuple(blocks), self.function.exported, self.function.entry,
        )
        validate_function(result)
        return result


def validate_function(function):
    """Validate TAC block edges, terminators, and three-address operands."""
    block_ids = [block.block_id for block in function.blocks]
    if len(block_ids) != len(set(block_ids)):
        raise TACValidationError("Basic block IDs must be unique")
    known_ids = set(block_ids)
    if function.entry_block not in known_ids:
        raise TACValidationError("Entry block does not exist")

    target_counts = {
        "jump": 1,
        "branch": 2,
        "iterator_branch": 2,
        "return": 0,
        "unreachable": 0,
    }
    instruction_shapes = {
        "constant": 1,
        "unary": 1,
        "binary": 2,
        "cast": 1,
        "field_get": 1,
        "index_get": 2,
        "declare": 1,
        "store": 1,
        "store_field": 2,
        "store_index": 3,
        "iterator_init": 1,
    }
    value_producing = {
        "constant", "unary", "binary", "cast", "call", "record_construct",
        "field_get", "index_get", "array", "iterator_init",
    }
    allowed_instructions = value_producing | {
        "builtin", "declare", "store", "store_field", "store_index",
    }

    for block in function.blocks:
        for instruction in block.instructions:
            if instruction.opcode not in allowed_instructions:
                raise TACValidationError(
                    f"Unknown TAC instruction '{instruction.opcode}'"
                )
            if instruction.opcode == "constant":
                if instruction.destination is None or len(instruction.operands) != 1:
                    raise TACValidationError(
                        "Constant instruction requires a destination and one literal"
                    )
            else:
                if any(not isinstance(value, str) for value in instruction.operands):
                    raise TACValidationError("TAC operands must be materialized values")
                expected = instruction_shapes.get(instruction.opcode)
                if expected is not None and len(instruction.operands) != expected:
                    raise TACValidationError(
                        f"Instruction '{instruction.opcode}' has an invalid operand count"
                    )

            requires_destination = (
                instruction.opcode in value_producing
                and not (
                    instruction.opcode == "builtin"
                    or instruction.type_name == "void"
                )
            ) or instruction.opcode in {"declare", "store"}
            if requires_destination and instruction.destination is None:
                raise TACValidationError(
                    f"Instruction '{instruction.opcode}' requires a destination"
                )
            if instruction.opcode in {"store_field", "store_index"} and instruction.destination is not None:
                raise TACValidationError(
                    f"Instruction '{instruction.opcode}' cannot have a destination"
                )

        terminator = block.terminator
        if terminator is None or terminator.opcode not in target_counts:
            raise TACValidationError(f"Invalid terminator in block {block.block_id}")
        if len(terminator.targets) != target_counts[terminator.opcode]:
            raise TACValidationError("Terminator has an invalid target count")
        if any(target not in known_ids for target in terminator.targets):
            raise TACValidationError("Terminator targets a missing block")
        if any(not isinstance(value, str) for value in terminator.operands):
            raise TACValidationError("Terminator operands must be materialized values")
        if terminator.opcode in {"branch", "iterator_branch"} and len(terminator.operands) != 1:
            raise TACValidationError("Conditional terminator requires one operand")
        if terminator.opcode == "branch" and terminator.type_name != "bool":
            raise TACValidationError("Branch terminator requires a bool condition")
        if terminator.opcode == "return":
            if function.return_type == "void" and terminator.operands:
                raise TACValidationError("Void function cannot return a value")
            if function.return_type != "void" and (
                len(terminator.operands) != 1
                or terminator.type_name != function.return_type
            ):
                raise TACValidationError(
                    f"Return terminator must return {function.return_type}"
                )
    return function


def lower_function(function):
    """Lower one CFG function into validated typed three-address code."""
    return _FunctionLowerer(function).lower()


def lower_cfg_project(project):
    """Lower every CFG function while preserving module and declaration order."""
    if not isinstance(project, CFGProject):
        raise TACLoweringError("Expected a CFGProject")
    modules = []
    for module in project.modules:
        declarations = []
        for declaration in module.declarations:
            if isinstance(declaration, CFGFunction):
                declarations.append(lower_function(declaration))
            elif isinstance(declaration, IRRecord):
                declarations.append(declaration)
            else:
                raise TACLoweringError(
                    f"Unsupported CFG declaration '{type(declaration).__name__}'"
                )
        modules.append(TACModule(
            module.module_name, module.imports, tuple(declarations)
        ))
    return TACProject(project.entry_module, tuple(modules))
