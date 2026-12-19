"""Bounded binary encoder for the Thangix native VM v1."""
import struct

MAGIC = b"THXB"
FORMAT_MAJOR = 1
FORMAT_MINOR = 0
HEADER = struct.Struct("<4sHHII")
INSTRUCTION = struct.Struct("<Bq")
HEADER_SIZE = HEADER.size
INSTRUCTION_SIZE = INSTRUCTION.size
MAX_INSTRUCTIONS = 1_000_000
MAX_LOCALS = 100_000
MAX_BYTECODE_BYTES = HEADER_SIZE + MAX_INSTRUCTIONS * INSTRUCTION_SIZE

CONST_INT, CONST_BOOL, LOAD_LOCAL, STORE_LOCAL = 0x01, 0x02, 0x03, 0x04
ADD, SUB, MUL, DIV, MOD, NEG, NOT = 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16
EQUAL, LESS, LESS_EQUAL, GREATER, GREATER_EQUAL = 0x20, 0x21, 0x22, 0x23, 0x24
JUMP, JUMP_IF_FALSE, POP, HALT = 0x30, 0x31, 0x40, 0xFF
_KNOWN = frozenset({CONST_INT, CONST_BOOL, LOAD_LOCAL, STORE_LOCAL, ADD, SUB, MUL, DIV, MOD, NEG, NOT, EQUAL, LESS, LESS_EQUAL, GREATER, GREATER_EQUAL, JUMP, JUMP_IF_FALSE, POP, HALT})
_ZERO = frozenset({ADD, SUB, MUL, DIV, MOD, NEG, NOT, EQUAL, LESS, LESS_EQUAL, GREATER, GREATER_EQUAL, POP, HALT})

class BytecodeEncodingError(ValueError):
    """The instruction sequence cannot be represented as THXB v1."""


def encode_program(instructions, local_count=0):
    """Encode objects with opcode/operand attributes into THXB v1 bytes."""
    if type(local_count) is not int or not 0 <= local_count <= MAX_LOCALS:
        raise BytecodeEncodingError("local_count is outside the supported range")
    try:
        code = tuple(instructions)
    except TypeError as exc:
        raise BytecodeEncodingError("instructions must be iterable") from exc
    if not code or len(code) > MAX_INSTRUCTIONS:
        raise BytecodeEncodingError("instruction count is outside the supported range")
    if HEADER_SIZE + len(code) * INSTRUCTION_SIZE > MAX_BYTECODE_BYTES:
        raise BytecodeEncodingError("encoded program exceeds the size limit")

    normalized = []
    for index, instruction in enumerate(code):
        opcode = getattr(instruction, "opcode", None)
        operand = getattr(instruction, "operand", None)
        if type(opcode) is not int or opcode not in _KNOWN:
            raise BytecodeEncodingError(f"unknown opcode at instruction {index}")
        if type(operand) is not int or not -(1 << 63) <= operand < (1 << 63):
            raise BytecodeEncodingError(f"operand is not signed i64 at instruction {index}")
        if opcode in _ZERO and operand != 0:
            raise BytecodeEncodingError(f"opcode requires zero operand at instruction {index}")
        if opcode == CONST_BOOL and operand not in (0, 1):
            raise BytecodeEncodingError(f"invalid boolean operand at instruction {index}")
        if opcode in (LOAD_LOCAL, STORE_LOCAL) and not 0 <= operand < local_count:
            raise BytecodeEncodingError(f"local index out of range at instruction {index}")
        if opcode in (JUMP, JUMP_IF_FALSE) and not 0 <= operand < len(code):
            raise BytecodeEncodingError(f"jump target out of range at instruction {index}")
        if opcode == HALT and index != len(code) - 1:
            raise BytecodeEncodingError("HALT must be the final instruction")
        normalized.append((opcode, operand))
    if normalized[-1][0] != HALT:
        raise BytecodeEncodingError("program must end with HALT")

    output = bytearray(HEADER.pack(MAGIC, FORMAT_MAJOR, FORMAT_MINOR, len(code), local_count))
    for opcode, operand in normalized:
        output.extend(INSTRUCTION.pack(opcode, operand))
    if len(output) > MAX_BYTECODE_BYTES:
        raise BytecodeEncodingError("encoded program exceeds the size limit")
    return bytes(output)