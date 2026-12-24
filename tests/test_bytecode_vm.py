import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.compiler import BytecodeCompiler, BytecodeCompileError
from thangix.vm import BytecodeVM
from thangix.bytecode import BytecodeProgram, Instruction
from thangix.runtime import Interpreter, RuntimeErrorThangix, ExecutionLimitError


def compile_source(source):
    program = Parser(Lexer(source).tokenize()).parse()
    return BytecodeCompiler().compile(program)


class BytecodeVMContractTests(unittest.TestCase):
    def execute(self, source, max_steps=100000):
        output = []
        bytecode = compile_source(source)
        BytecodeVM(output=output.append, max_steps=max_steps).run(bytecode)
        return output

    def test_literals_arithmetic_and_print_match_reference_output(self):
        self.assertEqual(
            self.execute('let total = 2 + 3 * 4\nprint(total, "ok", true, null)'),
            ["14 ok true null"],
        )

    def test_supported_programs_match_tree_walk_output(self):
        sources = (
            "let x = 8 / 2 + 3 * 4\nprint(x)",
            "print(false and missing)\nprint(true or missing)",
            'if 2 < 3 { print("yes") } else { print("no") }',
            "let i = 0\nwhile i < 4 { i = i + 1\nif i == 2 { continue }\nprint(i) }",
        )
        for source in sources:
            with self.subTest(source=source):
                expected = []
                program = Parser(Lexer(source).tokenize()).parse()
                Interpreter(output=expected.append).run(program)
                self.assertEqual(self.execute(source), expected)

    def test_assignment_updates_nearest_enclosing_scope(self):
        source = (
            "let total = 1\n"
            "if true { let local = 2\n total = total + local }\n"
            "print(total)"
        )
        self.assertEqual(self.execute(source), ["3"])

    def test_block_declaration_does_not_escape_scope(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Undefined variable 'hidden'"):
            self.execute("if true { let hidden = 7 }\nprint(hidden)")

    def test_if_else_executes_only_selected_branch(self):
        self.assertEqual(
            self.execute('if false { print("wrong") } else { print("right") }'),
            ["right"],
        )

    def test_and_or_short_circuit_without_evaluating_right_operand(self):
        self.assertEqual(
            self.execute("print(false and missing)\nprint(true or missing)"),
            ["false", "true"],
        )

    def test_while_break_and_continue_restore_outer_scope(self):
        source = (
            "let i = 0\n"
            "while i < 6 {\n"
            " i = i + 1\n"
            " if i == 2 { continue }\n"
            " if i == 5 { break }\n"
            " print(i)\n"
            "}\n"
            "print(i)"
        )
        self.assertEqual(self.execute(source), ["1", "3", "4", "5"])

    def test_while_loop_does_not_leak_body_scope(self):
        source = "let n = 0\nwhile n < 1 { let hidden = 9\n n = n + 1 }\nprint(n)"
        self.assertEqual(self.execute(source), ["1"])

    def test_unary_and_comparison_operators(self):
        self.assertEqual(
            self.execute("print(-4, !false, 2 <= 2, 3 != 4)"),
            ["-4 true true true"],
        )

    def test_execution_budget_stops_infinite_loop(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Execution step limit exceeded") as caught:
            self.execute("while true {}", max_steps=25)
        self.assertEqual(caught.exception.code, "E2007")

    def test_execution_limit_error_is_not_a_language_catchable_runtime_error(self):
        self.assertTrue(issubclass(ExecutionLimitError, RuntimeErrorThangix))

    def test_try_catch_is_rejected_in_v01_before_execution(self):
        with self.assertRaises(BytecodeCompileError):
            compile_source('try { print("before") } catch (error) {}')

    def test_unsupported_syntax_is_rejected_before_any_output(self):
        output = []
        program = Parser(Lexer('print("before")\nfn later() {}').tokenize()).parse()
        with self.assertRaises(BytecodeCompileError):
            BytecodeCompiler().compile(program)
        self.assertEqual(output, [])

    def test_compiler_rejects_break_outside_loop(self):
        with self.assertRaisesRegex(BytecodeCompileError, "inside a loop"):
            compile_source("break")

    def test_vm_rejects_invalid_budget_configuration(self):
        for value in (-1, 1.5, True, "10"):
            with self.subTest(max_steps=value):
                with self.assertRaisesRegex(ValueError, "non-negative integer"):
                    BytecodeVM(max_steps=value)

    def test_vm_preserves_host_output_callback_exceptions(self):
        program = compile_source('print("value")')

        def fail_output(value):
            raise IndexError("host output failure")

        with self.assertRaisesRegex(IndexError, "host output failure"):
            BytecodeVM(output=fail_output).run(program)

    def test_vm_rejects_stack_underflow(self):
        from thangix.bytecode import BytecodeProgram, Instruction

        malformed = BytecodeProgram((Instruction("PRINT", 1),), ())
        with self.assertRaisesRegex(BytecodeCompileError, "stack underflow"):
            BytecodeVM().run(malformed)

    def test_vm_rejects_malformed_jump_target(self):
        from thangix.bytecode import BytecodeProgram, Instruction

        malformed = BytecodeProgram((Instruction("JUMP", 999),), ())
        with self.assertRaisesRegex(BytecodeCompileError, "jump target"):
            BytecodeVM().run(malformed)


    def test_vm_rejects_non_instruction_entries(self):
        malformed_values = [None, "CONST", 123, {}]
        for value in malformed_values:
            with self.subTest(value=value):
                program = BytecodeProgram((value,), ())
                with self.assertRaisesRegex(BytecodeCompileError, "Invalid opcode"):
                    BytecodeVM().run(program)

    def test_vm_rejects_invalid_constant_types(self):
        for value in ([], {}, object()):
            with self.subTest(value=type(value).__name__):
                program = BytecodeProgram((Instruction("CONST", 0),), (value,))
                with self.assertRaisesRegex(BytecodeCompileError, "Invalid constant type"):
                    BytecodeVM().run(program)

    def test_vm_rejects_invalid_source_locations(self):
        invalid_locations = ((0, 1), (1, 0), (-1, 1), (1.5, 1), (True, 1), (1, False))
        for line, column in invalid_locations:
            with self.subTest(line=line, column=column):
                program = BytecodeProgram((Instruction("POP", None, line, column),), ())
                with self.assertRaises(BytecodeCompileError):
                    BytecodeVM().run(program)

    def test_vm_rejects_boolean_jump_target(self):
        program = BytecodeProgram((Instruction("JUMP", True),), ())
        with self.assertRaisesRegex(BytecodeCompileError, "jump target"):
            BytecodeVM().run(program)

    def test_vm_rejects_boolean_constant_index(self):
        program = BytecodeProgram((Instruction("CONST", True),), (123,))
        with self.assertRaisesRegex(BytecodeCompileError, "constant index"):
            BytecodeVM().run(program)

    def test_vm_rejects_inconsistent_stack_depth_at_control_flow_join(self):
        program = BytecodeProgram(
            (
                Instruction("CONST", 0),
                Instruction("JUMP_IF_FALSE", 4),
                Instruction("CONST", 1),
                Instruction("JUMP", 4),
                Instruction("PRINT", 1),
            ),
            (False, 123),
        )
        with self.assertRaisesRegex(BytecodeCompileError, "stack"):
            BytecodeVM._verify(program)

    def test_vm_rejects_scope_exit_at_root(self):
        program = BytecodeProgram((Instruction("EXIT_SCOPE"),), ())
        with self.assertRaisesRegex(BytecodeCompileError, "scope"):
            BytecodeVM._verify(program)

    def test_vm_rejects_scope_unwind_beyond_active_depth(self):
        program = BytecodeProgram((Instruction("UNWIND_SCOPES", 1),), ())
        with self.assertRaisesRegex(BytecodeCompileError, "scope"):
            BytecodeVM._verify(program)

    def test_vm_rejects_inconsistent_scope_depth_at_control_flow_join(self):
        program = BytecodeProgram(
            (
                Instruction("CONST", 0),
                Instruction("JUMP_IF_FALSE", 4),
                Instruction("ENTER_SCOPE"),
                Instruction("JUMP", 4),
                Instruction("EXIT_SCOPE"),
            ),
            (False,),
        )
        with self.assertRaisesRegex(BytecodeCompileError, "scope"):
            BytecodeVM._verify(program)


    def test_vm_rejects_invalid_operands_for_each_operand_opcode(self):
        malformed = (
            (Instruction("JUMP_IF_FALSE", True), "jump target"),
            (Instruction("DEFINE", None), "variable name"),
            (Instruction("LOAD", 1), "variable name"),
            (Instruction("STORE", ""), "variable name"),
            (Instruction("BINARY", "and"), "binary operator"),
            (Instruction("PRINT", True), "print argument count"),
            (Instruction("UNWIND_SCOPES", False), "scope unwind depth"),
        )
        for instruction, message in malformed:
            with self.subTest(opcode=instruction.opcode, operand=instruction.operand):
                program = BytecodeProgram((instruction,), ())
                with self.assertRaisesRegex(BytecodeCompileError, message):
                    BytecodeVM._verify(program)

    def test_vm_rejects_unexpected_operands_for_every_no_operand_opcode(self):
        no_operand_opcodes = (
            "POP", "NEGATE", "NOT", "TO_BOOL", "ENTER_SCOPE", "EXIT_SCOPE",
        )
        for opcode in no_operand_opcodes:
            with self.subTest(opcode=opcode):
                program = BytecodeProgram((Instruction(opcode, 0),), ())
                with self.assertRaisesRegex(BytecodeCompileError, "Unexpected operand"):
                    BytecodeVM._verify(program)

    def test_vm_rejects_non_tuple_program_containers(self):
        malformed_programs = (
            BytecodeProgram([], ()),
            BytecodeProgram((), []),
        )
        for program in malformed_programs:
            with self.subTest(instructions_type=type(program.instructions).__name__,
                              constants_type=type(program.constants).__name__):
                with self.assertRaisesRegex(BytecodeCompileError, "Malformed bytecode program"):
                    BytecodeVM._verify(program)


    def test_vm_rejects_negative_and_out_of_range_constant_indexes(self):
        for index in (-1, 1):
            with self.subTest(index=index):
                program = BytecodeProgram((Instruction("CONST", index),), (123,))
                with self.assertRaisesRegex(BytecodeCompileError, "constant index"):
                    BytecodeVM._verify(program)

    def test_vm_rejects_negative_and_out_of_range_jump_targets(self):
        for opcode in ("JUMP", "JUMP_IF_FALSE"):
            for target in (-1, 2):
                with self.subTest(opcode=opcode, target=target):
                    program = BytecodeProgram((Instruction(opcode, target),), ())
                    with self.assertRaisesRegex(BytecodeCompileError, "jump target"):
                        BytecodeVM._verify(program)

    def test_vm_accepts_jump_targets_at_exact_program_end(self):
        unconditional = BytecodeProgram((Instruction("JUMP", 1),), ())
        conditional = BytecodeProgram(
            (
                Instruction("CONST", 0),
                Instruction("JUMP_IF_FALSE", 2),
            ),
            (False,),
        )

        BytecodeVM().run(unconditional)
        BytecodeVM().run(conditional)


    def test_vm_rejects_instruction_subclasses_with_dynamic_opcode(self):
        class DynamicOpcodeInstruction(Instruction):
            opcode_reads = 0

            def __getattribute__(self, name):
                if name == "opcode":
                    type(self).opcode_reads += 1
                    return "CONST" if type(self).opcode_reads <= 3 else "UNKNOWN"
                return super().__getattribute__(name)

        instruction = DynamicOpcodeInstruction("CONST", 0)
        program = BytecodeProgram((instruction,), (123,))

        with self.assertRaisesRegex(BytecodeCompileError, "Invalid instruction type"):
            BytecodeVM._verify(program)

    def test_vm_rejects_bytecode_program_subclasses(self):
        class ExtendedBytecodeProgram(BytecodeProgram):
            pass

        program = ExtendedBytecodeProgram((Instruction("CONST", 0),), (123,))
        with self.assertRaisesRegex(BytecodeCompileError, "Expected an exact BytecodeProgram"):
            BytecodeVM._verify(program)


    def test_vm_rejects_instruction_tuple_subclasses(self):
        class DynamicInstructions(tuple):
            def __iter__(self):
                return iter((Instruction("CONST", 0),))

            def __getitem__(self, index):
                if index == 0:
                    return Instruction("POP")
                return super().__getitem__(index)

        instructions = DynamicInstructions((Instruction("CONST", 0),))
        program = BytecodeProgram(instructions, (123,))
        with self.assertRaisesRegex(BytecodeCompileError, "Malformed bytecode program"):
            BytecodeVM._verify(program)

    def test_vm_rejects_constant_tuple_subclasses(self):
        class DynamicConstants(tuple):
            def __iter__(self):
                return iter((123,))

            def __getitem__(self, index):
                if index == 0:
                    return object()
                return super().__getitem__(index)

        constants = DynamicConstants((123,))
        program = BytecodeProgram((Instruction("CONST", 0),), constants)
        with self.assertRaisesRegex(BytecodeCompileError, "Malformed bytecode program"):
            BytecodeVM._verify(program)


if __name__ == "__main__":
    unittest.main()
