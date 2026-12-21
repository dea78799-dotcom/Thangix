import unittest

from thangix.lexer import Lexer
from thangix.parser import Binary, ExpressionStatement, Located, Parser
from thangix.native_compiler import (
    ADD, CONST_BOOL, CONST_INT, EQUAL, HALT, JUMP, JUMP_IF_FALSE,
    LESS, MUL, NEG, NOT, POP, LOAD_LOCAL, STORE_LOCAL, SUB, CompileError,
    compile_expression, compile_program,
)


def parse_expression(source):
    program = Parser(Lexer(source).tokenize()).parse()
    statement = program.statements[0]
    if isinstance(statement, Located):
        statement = statement.statement
    if not isinstance(statement, ExpressionStatement):
        raise AssertionError("Expected expression statement")
    return statement.expression


class NativeCompilerTests(unittest.TestCase):
    def test_compiles_multiple_statements_with_local_variables_and_assignment(self):
        program = Parser(Lexer("1 + 2\nlet total = 40\ntotal = total + 2\ntotal * 1\n").tokenize()).parse()
        compiled = compile_program(program)
        self.assertEqual(compiled.local_count, 1)
        self.assertEqual(compiled.result_type, "int")
        self.assertEqual(
            [(item.opcode, item.operand) for item in compiled.instructions],
            [(CONST_INT, 1), (CONST_INT, 2), (ADD, 0), (POP, 0),
             (CONST_INT, 40), (STORE_LOCAL, 0),
             (LOAD_LOCAL, 0), (CONST_INT, 2), (ADD, 0), (STORE_LOCAL, 0),
             (LOAD_LOCAL, 0), (CONST_INT, 1), (MUL, 0), (HALT, 0)],
        )

    def test_compiles_short_circuit_control_flow_with_locals(self):
        program = Parser(Lexer("let flag = true and false\nflag\n").tokenize()).parse()
        compiled = compile_program(program)
        self.assertEqual(compiled.local_count, 1)
        self.assertEqual(compiled.result_type, "bool")
        self.assertIn(JUMP_IF_FALSE, [item.opcode for item in compiled.instructions])
        self.assertIn(LOAD_LOCAL, [item.opcode for item in compiled.instructions])

    def test_rejects_assignment_to_undefined_local(self):
        program = Parser(Lexer("missing = 3\n").tokenize()).parse()
        with self.assertRaises(CompileError):
            compile_program(program)

    def test_integer_precedence_and_arithmetic(self):
        compiled = compile_expression(parse_expression("2 + 3 * 4"))
        self.assertEqual(compiled.result_type, "int")
        self.assertEqual(
            [(item.opcode, item.operand) for item in compiled.instructions],
            [(CONST_INT, 2), (CONST_INT, 3), (CONST_INT, 4),
             (MUL, 0), (ADD, 0), (HALT, 0)],
        )

    def test_comparison_and_boolean_negation(self):
        compiled = compile_expression(parse_expression("!(8 >= 5)"))
        self.assertEqual(compiled.result_type, "bool")
        self.assertEqual(
            [item.opcode for item in compiled.instructions],
            [CONST_INT, CONST_INT, 0x24, NOT, HALT],
        )

    def test_short_circuit_and_emits_valid_forward_jumps(self):
        compiled = compile_expression(parse_expression("true and false"))
        code = compiled.instructions
        self.assertEqual(code[0], type(code[0])(CONST_BOOL, 1))
        self.assertEqual(code[1].opcode, JUMP_IF_FALSE)
        self.assertEqual(code[2], type(code[2])(CONST_BOOL, 0))
        self.assertEqual(code[3].opcode, JUMP)
        self.assertEqual(code[4], type(code[4])(CONST_BOOL, 0))
        self.assertEqual(code[-1].opcode, HALT)
        self.assertEqual(code[1].operand, 4)
        self.assertEqual(code[3].operand, 5)

    def test_short_circuit_or_emits_valid_forward_jumps(self):
        compiled = compile_expression(parse_expression("false or true"))
        code = compiled.instructions
        self.assertEqual(code[1].opcode, JUMP_IF_FALSE)
        self.assertEqual(code[2], type(code[2])(CONST_BOOL, 1))
        self.assertEqual(code[3].opcode, JUMP)
        self.assertEqual(code[1].operand, 4)
        self.assertEqual(code[3].operand, 5)

    def test_equality_and_inequality(self):
        equal = compile_expression(parse_expression("true == false"))
        unequal = compile_expression(parse_expression("1 != 2"))
        self.assertEqual([i.opcode for i in equal.instructions], [CONST_BOOL, CONST_BOOL, EQUAL, HALT])
        self.assertEqual([i.opcode for i in unequal.instructions], [CONST_INT, CONST_INT, EQUAL, NOT, HALT])

    def test_rejects_semantics_not_supported_by_vm_v1(self):
        for source in ('1 / 2', '1 % 2', '1.5 + 2', '"a" + "b"', 'name + 1'):
            with self.subTest(source=source):
                with self.assertRaises(CompileError):
                    compile_expression(parse_expression(source))

    def test_rejects_i64_overflowing_literal(self):
        with self.assertRaises(CompileError):
            compile_expression(parse_expression("9223372036854775808"))

    def test_rejects_mixed_type_comparison(self):
        with self.assertRaises(CompileError):
            compile_expression(parse_expression("1 == true"))


    def test_compiles_if_else_with_mutable_local_and_merge(self):
        program = Parser(Lexer(
            "let value = 0\n"
            "if value < 3 {\n"
            "value = value + 1\n"
            "} else {\n"
            "value = 9\n"
            "}\n"
            "value\n"
        ).tokenize()).parse()
        compiled = compile_program(program)
        code = compiled.instructions
        self.assertEqual(compiled.local_count, 1)
        self.assertEqual(compiled.result_type, "int")
        self.assertEqual(code[0], type(code[0])(CONST_INT, 0))
        self.assertEqual(code[1], type(code[1])(STORE_LOCAL, 0))
        self.assertEqual(code[2].opcode, LOAD_LOCAL)
        self.assertEqual(code[4].opcode, LESS)
        self.assertEqual(code[5].opcode, JUMP_IF_FALSE)
        self.assertEqual(code[9].opcode, STORE_LOCAL)
        self.assertEqual(code[10].opcode, JUMP)
        self.assertEqual(code[-2], type(code[-2])(LOAD_LOCAL, 0))
        self.assertEqual(code[-1].opcode, HALT)

    def test_compiles_while_loop_with_loop_carried_mutable_local(self):
        program = Parser(Lexer(
            "let count = 0\n"
            "while count < 3 {\n"
            "count = count + 1\n"
            "}\n"
            "count\n"
        ).tokenize()).parse()
        compiled = compile_program(program)
        code = compiled.instructions
        self.assertEqual(compiled.local_count, 1)
        self.assertEqual(compiled.result_type, "int")
        self.assertEqual(code[0], type(code[0])(CONST_INT, 0))
        self.assertEqual(code[1], type(code[1])(STORE_LOCAL, 0))
        self.assertEqual(code[2].opcode, LOAD_LOCAL)
        self.assertEqual(code[4].opcode, LESS)
        self.assertEqual(code[5].opcode, JUMP_IF_FALSE)
        self.assertEqual(code[6].opcode, LOAD_LOCAL)
        self.assertEqual(code[10].opcode, JUMP)
        self.assertEqual(code[10].operand, 2)
        self.assertEqual(code[11].opcode, LOAD_LOCAL)
        self.assertEqual(code[12].opcode, HALT)


    def assert_valid_jump_targets(self, compiled):
        code = compiled.instructions
        for index, instruction in enumerate(code):
            if instruction.opcode in (JUMP, JUMP_IF_FALSE):
                self.assertGreaterEqual(instruction.operand, 0, f"negative target at {index}")
                self.assertLess(instruction.operand, len(code), f"out-of-range target at {index}")
        self.assertEqual(code[-1].opcode, HALT)

    def test_compiles_nested_if_inside_while(self):
        source = (
            "let count = 0\\n"
            "while count < 2 {\\n"
            "if count == 0 {\\n"
            "count = count + 1\\n"
            "} else {\\n"
            "count = count + 1\\n"
            "}\\n"
            "}\\n"
            "count\\n"
        )
        compiled = compile_program(Parser(Lexer(source).tokenize()).parse())
        opcodes = [item.opcode for item in compiled.instructions]
        self.assertEqual(compiled.local_count, 1)
        self.assertEqual(compiled.result_type, "int")
        self.assertGreaterEqual(opcodes.count(JUMP_IF_FALSE), 2)
        self.assertGreaterEqual(opcodes.count(JUMP), 2)
        self.assert_valid_jump_targets(compiled)

    def test_compiles_while_inside_if_else(self):
        source = (
            "let count = 0\\n"
            "if true {\\n"
            "while count < 2 {\\n"
            "count = count + 1\\n"
            "}\\n"
            "} else {\\n"
            "count = 9\\n"
            "}\\n"
            "count\\n"
        )
        compiled = compile_program(Parser(Lexer(source).tokenize()).parse())
        opcodes = [item.opcode for item in compiled.instructions]
        self.assertEqual(compiled.result_type, "int")
        self.assertGreaterEqual(opcodes.count(JUMP_IF_FALSE), 2)
        self.assertGreaterEqual(opcodes.count(JUMP), 2)
        self.assert_valid_jump_targets(compiled)

    def test_compiles_nested_if_else_and_no_else_branch(self):
        source = (
            "let value = 1\\n"
            "if value == 1 {\\n"
            "if value < 2 {\\n"
            "value = value + 1\\n"
            "}\\n"
            "} else {\\n"
            "value = 7\\n"
            "}\\n"
            "value\\n"
        )
        compiled = compile_program(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(compiled.result_type, "int")
        self.assertGreaterEqual(
            [item.opcode for item in compiled.instructions].count(JUMP_IF_FALSE), 2
        )
        self.assert_valid_jump_targets(compiled)

    def test_rejects_non_boolean_if_and_while_conditions(self):
        for source in (
            "if 1 {\\nlet value = 2\\n}\\n",
            "while 1 {\\nlet value = 2\\n}\\n",
        ):
            with self.subTest(source=source):
                program = Parser(Lexer(source).tokenize()).parse()
                with self.assertRaisesRegex(CompileError, "condition must be boolean"):
                    compile_program(program)

    def test_rejects_unsupported_control_flow_block_statements(self):
        sources = (
            "let value = 0\\nif true {\\nlet inner = 1\\n}\\nvalue\\n",
            "let value = 0\\nwhile false {\\nfor item in [1] {\\nvalue = 1\\n}\\n}\\nvalue\\n",
            "let value = 0\\nwhile false {\\nbreak\\n}\\nvalue\\n",
            "let value = 0\\nwhile false {\\ncontinue\\n}\\nvalue\\n",
            "let value = 0\\nif true {\\nprint(value)\\n}\\nvalue\\n",
        )
        for source in sources:
            with self.subTest(source=source):
                program = Parser(Lexer(source).tokenize()).parse()
                with self.assertRaises(CompileError):
                    compile_program(program)


if __name__ == "__main__":
    unittest.main()
