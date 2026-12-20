import os
import unittest

from thangix.lexer import Lexer
from thangix.native_compiler import CompileError, compile_expression
from thangix.native_runtime import (
    NativeExecutionError,
    NativeOverflowError,
    execute_expression,
    execute_expression_compatible,
)
from thangix.parser import ExpressionStatement, Located, Parser
from thangix.runtime import Interpreter, RuntimeErrorThangix


LIBRARY = os.environ.get("THANGIX_NATIVE_LIBRARY")


def parse_expression(source):
    program = Parser(Lexer(source).tokenize()).parse()
    statement = program.statements[0]
    if isinstance(statement, Located):
        statement = statement.statement
    if not isinstance(statement, ExpressionStatement):
        raise AssertionError("Expected expression statement")
    return statement.expression


class NativeCompilerIntegerBoundaryTests(unittest.TestCase):
    def test_signed_i64_minimum_literal_is_compiled_exactly(self):
        compiled = compile_expression(parse_expression("-9223372036854775808"))
        self.assertEqual(compiled.instructions[0].operand, -(1 << 63))

    def test_positive_i64_overflowing_literal_is_rejected_for_fallback(self):
        with self.assertRaises(CompileError):
            compile_expression(parse_expression("9223372036854775808"))

    def test_python_fallback_preserves_the_4096_bit_integer_limit(self):
        boundary_value = 1 << 4095
        boundary = execute_expression_compatible(parse_expression(str(boundary_value)))
        self.assertEqual(boundary.value, boundary_value)
        self.assertEqual(boundary.backend, "python")

        over_limit = parse_expression(str(1 << 4096))
        with self.assertRaises(RuntimeErrorThangix):
            execute_expression_compatible(over_limit)


@unittest.skipUnless(LIBRARY, "native library path is not configured")
class NativeRuntimeConformanceTests(unittest.TestCase):
    def test_native_results_match_python_reference(self):
        expressions = (
            "1 + 2 * 3",
            "-(9 - 12)",
            "7 >= 7",
            "true == false",
            "!(1 < 2)",
            "true and (4 > 2)",
            "false and (4 > 2)",
            "true or (4 < 2)",
            "false or (4 < 2)",
            "(12 - 5) * (3 + 1)",
            "-9223372036854775808",
        )
        for source in expressions:
            with self.subTest(source=source):
                expression = parse_expression(source)
                expected = Interpreter().evaluate(expression)
                actual, steps, max_stack_depth = execute_expression(
                    expression, library_path=LIBRARY
                )
                self.assertEqual(actual, expected)
                self.assertGreater(steps, 0)
                self.assertGreaterEqual(max_stack_depth, 0)

    def test_overflow_uses_python_fallback_and_preserves_exact_value(self):
        expressions = (
            "9223372036854775807 + 1",
            "-9223372036854775808 - 1",
            "3037000500 * 3037000500",
            "-(-9223372036854775807 - 1)",
            "9223372036854775808",
            "-9223372036854775809",
        )
        for source in expressions:
            with self.subTest(source=source):
                expression = parse_expression(source)
                expected = Interpreter().evaluate(expression)
                actual = execute_expression_compatible(
                    expression, library_path=LIBRARY
                )
                self.assertEqual(actual.value, expected)
                self.assertEqual(actual.backend, "python")
                self.assertEqual(actual.steps, 0)

    def test_native_overflow_is_a_specific_error_not_a_generic_vm_error(self):
        expression = parse_expression("9223372036854775807 + 1")
        with self.assertRaises(NativeOverflowError):
            execute_expression(expression, library_path=LIBRARY)

    def test_step_limit_is_not_silently_fallbacked(self):
        expression = parse_expression("1 + 2")
        with self.assertRaises(NativeExecutionError):
            execute_expression_compatible(
                expression, library_path=LIBRARY, max_steps=1
            )


if __name__ == "__main__":
    unittest.main()
