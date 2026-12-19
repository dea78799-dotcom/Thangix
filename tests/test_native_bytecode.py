import unittest
from thangix.native_compiler import Instruction, CONST_BOOL, CONST_INT, HALT, JUMP_IF_FALSE
from thangix.native_bytecode import (ADD, FORMAT_MAJOR, FORMAT_MINOR, HEADER, HEADER_SIZE, INSTRUCTION, INSTRUCTION_SIZE, MAGIC, BytecodeEncodingError, encode_program)

class NativeBytecodeTests(unittest.TestCase):
    def test_header_and_fixed_width_records(self):
        encoded = encode_program((Instruction(CONST_INT, 42), Instruction(HALT, 0)))
        self.assertEqual(HEADER.unpack_from(encoded), (MAGIC, FORMAT_MAJOR, FORMAT_MINOR, 2, 0))
        self.assertEqual(len(encoded), HEADER_SIZE + 2 * INSTRUCTION_SIZE)
        self.assertEqual(INSTRUCTION.unpack_from(encoded, HEADER_SIZE), (CONST_INT, 42))

    def test_boolean_and_jump_encoding(self):
        code = (Instruction(CONST_BOOL, 0), Instruction(JUMP_IF_FALSE, 3), Instruction(CONST_BOOL, 1), Instruction(HALT, 0))
        encoded = encode_program(code)
        self.assertEqual(INSTRUCTION.unpack_from(encoded, HEADER_SIZE + INSTRUCTION_SIZE), (JUMP_IF_FALSE, 3))

    def test_rejects_invalid_opcodes_and_operands(self):
        invalid = ((Instruction(0x7E, 0),), (Instruction(CONST_BOOL, 2), Instruction(HALT, 0)), (Instruction(ADD, 1), Instruction(HALT, 0)), (Instruction(CONST_INT, 1 << 63), Instruction(HALT, 0)))
        for code in invalid:
            with self.subTest(code=code), self.assertRaises(BytecodeEncodingError):
                encode_program(code)

    def test_validates_jump_and_local_ranges(self):
        with self.assertRaises(BytecodeEncodingError):
            encode_program((Instruction(0x30, 9), Instruction(HALT, 0)))
        with self.assertRaises(BytecodeEncodingError):
            encode_program((Instruction(0x03, 0), Instruction(HALT, 0)))
        self.assertEqual(len(encode_program((Instruction(0x03, 0), Instruction(HALT, 0)), local_count=1)), HEADER_SIZE + 2 * INSTRUCTION_SIZE)

    def test_requires_one_terminal_halt(self):
        for code in ((Instruction(CONST_INT, 1),), (Instruction(HALT, 0), Instruction(HALT, 0))):
            with self.subTest(code=code), self.assertRaises(BytecodeEncodingError):
                encode_program(code)

    def test_validates_local_count_and_input_type(self):
        for count in (-1, 100001, True):
            with self.subTest(count=count), self.assertRaises(BytecodeEncodingError):
                encode_program((Instruction(HALT, 0),), local_count=count)
        with self.assertRaises(BytecodeEncodingError):
            encode_program(None)

if __name__ == "__main__":
    unittest.main()