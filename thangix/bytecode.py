from dataclasses import dataclass


@dataclass(frozen=True)
class Instruction:
    opcode: str
    operand: object = None
    line: int = None
    column: int = None


@dataclass(frozen=True)
class BytecodeProgram:
    instructions: tuple
    constants: tuple = ()
