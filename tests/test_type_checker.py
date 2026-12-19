import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.type_checker import TypeAnalysisError, analyze_types, infer_expression
from thangix.types import ANY, BOOL, FLOAT, INT, STRING, UNKNOWN, array_of, dict_of


def parse_expression(source):
    program = Parser(Lexer("let result = " + source).tokenize()).parse()
    return program.statements[0].statement.initializer


class ExpressionTypeInferenceTests(unittest.TestCase):
    def infer(self, source, scope=None):
        return infer_expression(parse_expression(source), scope=scope)

    def test_primitive_literals(self):
        self.assertIs(self.infer("true"), BOOL)
        self.assertIs(self.infer("12"), INT)
        self.assertIs(self.infer("1.5"), FLOAT)
        self.assertIs(self.infer('"text"'), STRING)

    def test_array_infers_union_of_elements(self):
        value = self.infer('[1, 2.5, "x"]')
        self.assertEqual(value.kind, "Array")
        self.assertEqual(str(value.arguments[0]), "Union<Float, Int, String>")

    def test_empty_array_has_unknown_element_type(self):
        self.assertEqual(self.infer("[]"), array_of(UNKNOWN))

    def test_dictionary_infers_union_of_values(self):
        value = self.infer('{"a": 1, "b": "x"}')
        self.assertEqual(value.kind, "Dict")
        self.assertEqual(str(value.arguments[1]), "Union<Int, String>")

    def test_numeric_arithmetic_and_promotion(self):
        self.assertIs(self.infer("1 + 2"), INT)
        self.assertIs(self.infer("1 + 2.0"), FLOAT)
        self.assertIs(self.infer("4 / 2"), FLOAT)
        self.assertIs(self.infer("5 % 2"), INT)

    def test_string_concatenation(self):
        self.assertIs(self.infer('"a" + "b"'), STRING)

    def test_comparison_and_logical_operators_return_bool(self):
        self.assertIs(self.infer("1 < 2"), BOOL)
        self.assertIs(self.infer("true and false"), BOOL)
        self.assertIs(self.infer('1 == "1"'), BOOL)

    def test_unary_operators(self):
        self.assertIs(self.infer("-2"), INT)
        self.assertIs(self.infer("!0"), BOOL)

    def test_rejects_incompatible_addition(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.infer('1 + "x"')
        self.assertEqual(caught.exception.code, "E5101")

    def test_rejects_non_numeric_unary_minus(self):
        with self.assertRaises(TypeAnalysisError):
            self.infer('-"x"')

    def test_rejects_non_integer_array_index(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.infer('[1, 2][1.5]')
        self.assertEqual(caught.exception.code, "E5102")

    def test_array_string_and_dictionary_indexing(self):
        self.assertIs(self.infer("[1, 2][0]"), INT)
        self.assertIs(self.infer('"abc"[0]'), STRING)
        self.assertIs(self.infer('{"a": 1}["a"]'), INT)

    def test_dictionary_rejects_non_string_key(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.infer('{"a": 1}[0]')
        self.assertEqual(caught.exception.code, "E5102")

    def test_unknown_and_any_remain_permissive(self):
        self.assertIs(self.infer('value + "x"', {"value": UNKNOWN}), UNKNOWN)
        self.assertIs(self.infer('value + "x"', {"value": ANY}), UNKNOWN)

    def test_statement_analysis_tracks_immutable_bindings(self):
        program = Parser(Lexer('let count = 1\nprint(count + 2)').tokenize()).parse()
        self.assertIs(analyze_types(program), program)

    def test_reassignment_widens_conflicting_types(self):
        program = Parser(Lexer('let value = 1\nvalue = "text"\nprint(value + 2)').tokenize()).parse()
        self.assertIs(analyze_types(program), program)

    def test_for_loop_infers_array_element_type(self):
        program = Parser(Lexer('for item in [1, 2] { print(item + 1) }').tokenize()).parse()
        self.assertIs(analyze_types(program), program)


    def test_index_assignment_widens_array_element_type(self):
        program = Parser(Lexer(
            'let values = [1]\\nvalues[0] = "x"\\nprint(values[0] + 2)'
        ).tokenize()).parse()
        with self.assertRaises(TypeAnalysisError) as caught:
            analyze_types(program)
        self.assertEqual(caught.exception.code, "E5101")

    def test_index_assignment_widens_dictionary_value_type(self):
        program = Parser(Lexer(
            'let values = {"a": 1}\\nvalues["a"] = "x"\\nprint(values["a"] + 2)'
        ).tokenize()).parse()
        with self.assertRaises(TypeAnalysisError) as caught:
            analyze_types(program)
        self.assertEqual(caught.exception.code, "E5101")

    def test_type_error_has_statement_location(self):
        program = Parser(Lexer('let value = 1\nprint(value + "x")').tokenize()).parse()
        with self.assertRaises(TypeAnalysisError) as caught:
            analyze_types(program)
        self.assertEqual(caught.exception.code, "E5101")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))


if __name__ == "__main__":
    unittest.main()
