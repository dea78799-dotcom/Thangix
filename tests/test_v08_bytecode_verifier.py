import unittest

from thangix.v08.bytecode import (
    BCBlock, BCFunction, BCInstruction, BCModule, BCTerminator,
    BytecodeError, BytecodeProgram, verify_function, verify_program,
)
from thangix.v08.ir import IRParameter
)


class ThangixV08BytecodeVerifierTests(unittest.TestCase):
    def function(self, instructions=(), terminator=None, registers=()):
        return BCFunction(
            "check", (), (), "void", 0, tuple(registers),
            (BCBlock(0, tuple(instructions), terminator or BCTerminator("return")),),
        )

    def test_rejects_unknown_opcode(self):
        function = self.function(
            (BCInstruction("execute_shell"),), registers=()
        )
        with self.assertRaisesRegex(BytecodeError, "Unknown bytecode instruction"):
            verify_function(function)

    def test_rejects_destination_outside_register_frame(self):
        function = self.function(
            (BCInstruction("constant", 2, (1,), "i32"),),
            registers=("%0",),
        )
        with self.assertRaisesRegex(BytecodeError, "register index"):
            verify_function(function)

    def test_rejects_non_boolean_branch(self):
        function = BCFunction(
            "check", (), (), "void", 0, ("%0",),
            (
                BCBlock(0, (), BCTerminator("branch", (0,), (1, 1), "i32")),
                BCBlock(1, (), BCTerminator("return")),
            ),
        )
        with self.assertRaisesRegex(BytecodeError, "bool condition"):
            verify_function(function)

    def test_rejects_duplicate_parameter_registers(self):
        function = BCFunction(
            "check", (IRParameter("first", "i32"), IRParameter("second", "i32")),
            (0, 0), "void", 0, ("%0", "%1"),
            (BCBlock(0, (), BCTerminator("return")),),
        )
        with self.assertRaisesRegex(BytecodeError, "must be unique"):
            verify_function(function)

    def test_program_requires_one_entry_in_entry_module(self):
        function = BCFunction(
            "helper", (), (), "void", 0, (),
            (BCBlock(0, (), BCTerminator("return")),),
        )
        program = BytecodeProgram("app", (BCModule("app", (), (function,)),))
        with self.assertRaisesRegex(BytecodeError, "exactly one entry"):
            verify_program(program)


if __name__ == "__main__":
    unittest.main()
