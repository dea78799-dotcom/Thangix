import os
import unittest

from thangix.lexer import Lexer
from thangix.native_runtime import execute_expression
from thangix.parser import ExpressionStatement, Located, Parser
from thangix.runtime import Interpreter


LIBRARY = os.environ.get("THANGIX_NATIVE_LIBRARY")


def parse_expression(source):
    program = Parser(Lexer(source).tokenize()).parse()
    statement = program.statements[0]
    if isinstance(statement, Located):
        statement = statement.statement
    if not isinstance(statement, ExpressionStatement):
        raise AssertionError("Expected expression statement")
    return statement.expression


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


if __name__ == "__main__":
    unittest.main()
