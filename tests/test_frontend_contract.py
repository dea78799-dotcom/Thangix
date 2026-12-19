import unittest
from unittest.mock import patch

from thangix.lexer import Lexer, LexerError
from thangix.parser import (
    ArrayLiteral,
    Binary,
    Call,
    DictionaryLiteral,
    ExpressionStatement,
    If,
    Let,
    Parser,
    ParseError,
    TryCatch,
    Unary,
)


class LexerContractTests(unittest.TestCase):
    def tokenize(self, source):
        return Lexer(source).tokenize()

    def test_keywords_and_identifiers_are_distinguished(self):
        tokens = self.tokenize("let value_2 = true")
        self.assertEqual(
            [(token.kind, token.value) for token in tokens],
            [
                ("let", "let"),
                ("IDENT", "value_2"),
                ("=", "="),
                ("true", "true"),
                ("EOF", None),
            ],
        )

    def test_integer_and_decimal_literals(self):
        tokens = self.tokenize("0 42 3.125")
        self.assertEqual(
            [(token.kind, token.value) for token in tokens],
            [
                ("NUMBER", 0),
                ("NUMBER", 42),
                ("NUMBER", 3.125),
                ("EOF", None),
            ],
        )

    def test_string_escapes_are_decoded(self):
        token = self.tokenize(r'"line\nnext\t\"quote\"\\slash"')[0]
        self.assertEqual(token.kind, "STRING")
        self.assertEqual(token.value, 'line\nnext\t"quote"\\slash')

    def test_comments_end_at_newline(self):
        tokens = self.tokenize("let a = 1 // ignored\nlet b = 2")
        self.assertEqual(
            [token.kind for token in tokens],
            ["let", "IDENT", "=", "NUMBER", "NEWLINE", "let", "IDENT", "=", "NUMBER", "EOF"],
        )

    def test_semicolon_token_preserves_separator_identity(self):
        tokens = self.tokenize("let a = 1; let b = 2")
        self.assertEqual(tokens[4].kind, "NEWLINE")
        self.assertEqual(tokens[4].value, ";")

    def test_semicolons_separate_statements(self):
        tokens = self.tokenize("let a = 1; let b = 2")
        self.assertEqual(
            [token.kind for token in tokens],
            ["let", "IDENT", "=", "NUMBER", "NEWLINE", "let", "IDENT", "=", "NUMBER", "EOF"],
        )

    def test_multiline_token_locations(self):
        tokens = self.tokenize("let a = 1\n  print(a)")
        self.assertEqual((tokens[4].line, tokens[4].column), (1, 10))
        self.assertEqual((tokens[5].line, tokens[5].column), (2, 3))

    def test_eof_location_after_trailing_newline(self):
        eof = self.tokenize("print(1)\n")[-1]
        self.assertEqual(eof.kind, "EOF")
        self.assertEqual((eof.line, eof.column), (2, 1))

    def test_crlf_is_one_newline_with_correct_locations(self):
        tokens = self.tokenize("let a = 1\r\nlet b = 2")
        self.assertEqual(tokens[4].kind, "NEWLINE")
        self.assertEqual((tokens[4].line, tokens[4].column), (1, 10))
        self.assertEqual((tokens[5].line, tokens[5].column), (2, 1))
        self.assertEqual((tokens[-1].line, tokens[-1].column), (2, 10))

    def test_carriage_return_ends_line_comment(self):
        tokens = self.tokenize("let a = 1\r// ignored\rlet b = 2")
        self.assertEqual([token.kind for token in tokens],
                         ["let", "IDENT", "=", "NUMBER", "NEWLINE",
                          "NEWLINE", "let", "IDENT", "=", "NUMBER", "EOF"])
        self.assertEqual((tokens[6].line, tokens[6].column), (3, 1))

    def test_carriage_return_terminates_string(self):
        with self.assertRaises(LexerError) as caught:
            self.tokenize('"before\rafter"')
        self.assertEqual(caught.exception.code, "E0002")

    def test_invalid_character_is_rejected(self):
        with self.assertRaises(LexerError):
            self.tokenize("let value = @ 1")

    def test_nul_character_is_rejected_in_source(self):
        with self.assertRaises(LexerError) as caught:
            self.tokenize("let value = 1\0\nprint(2)")
        self.assertEqual(caught.exception.code, "E0001")
        self.assertEqual((caught.exception.line, caught.exception.column), (1, 14))

    def test_nul_character_is_rejected_inside_comments(self):
        with self.assertRaises(LexerError) as caught:
            self.tokenize("// comment\0\nprint(2)")
        self.assertEqual(caught.exception.code, "E0001")

    def test_nul_character_is_rejected_inside_strings(self):
        with self.assertRaises(LexerError) as caught:
            self.tokenize('"before\0after"')
        self.assertEqual(caught.exception.code, "E0001")



    def test_oversized_string_literal_is_rejected_during_lexing(self):
        with self.assertRaisesRegex(LexerError, "String literal exceeds 1000000") as caught:
            self.tokenize('"' + ("x" * 1_000_001) + '"')
        self.assertEqual(caught.exception.code, "E0005")

    def test_source_size_limit_is_enforced(self):
        with patch("thangix.lexer.MAX_SOURCE_SIZE", 4):
            with self.assertRaisesRegex(LexerError, "Source exceeds 4 character limit") as caught:
                self.tokenize("12345")
        self.assertEqual(caught.exception.code, "E0006")

    def test_token_count_limit_is_enforced(self):
        with patch("thangix.lexer.MAX_TOKENS", 2):
            with self.assertRaisesRegex(LexerError, "Token count exceeds 2 token limit") as caught:
                self.tokenize("1 2 3")
        self.assertEqual(caught.exception.code, "E0007")

    def test_oversized_integer_literal_is_rejected(self):
        with self.assertRaisesRegex(LexerError, "1234 digit limit") as caught:
            self.tokenize("9" * 1235)
        self.assertEqual(caught.exception.code, "E0004")

    def test_decimal_digit_limit_excludes_decimal_point(self):
        with patch("thangix.lexer.MAX_NUMBER_DIGITS", 3):
            self.assertEqual(self.tokenize("12.3")[0].value, 12.3)
            with self.assertRaisesRegex(LexerError, "3 digit limit") as caught:
                self.tokenize("12.34")
        self.assertEqual(caught.exception.code, "E0004")

    def test_non_finite_decimal_literal_is_rejected(self):
        with self.assertRaisesRegex(LexerError, "outside the supported range") as caught:
            self.tokenize("9" * 309 + ".0")
        self.assertEqual(caught.exception.code, "E0004")

    def test_non_ascii_digit_is_rejected_as_invalid_character(self):
        with self.assertRaises(LexerError) as caught:
            self.tokenize("²")
        self.assertEqual(caught.exception.code, "E0001")

class ParserContractTests(unittest.TestCase):
    def parse_one(self, source):
        program = Parser(Lexer(source).tokenize()).parse()
        self.assertEqual(len(program.statements), 1)
        return program.statements[0].statement

    def test_arithmetic_precedence_and_left_associativity(self):
        statement = self.parse_one("let result = 10 - 3 - 2")
        self.assertIsInstance(statement, Let)
        expression = statement.initializer
        self.assertIsInstance(expression, Binary)
        self.assertEqual(expression.operator, "-")
        self.assertIsInstance(expression.left, Binary)
        self.assertEqual(expression.left.operator, "-")

    def test_logical_precedence(self):
        statement = self.parse_one("let result = true or false and false")
        expression = statement.initializer
        self.assertEqual(expression.operator, "or")
        self.assertEqual(expression.right.operator, "and")

    def test_unary_operators_bind_before_binary_operators(self):
        statement = self.parse_one("let result = -2 * !false")
        expression = statement.initializer
        self.assertIsInstance(expression, Binary)
        self.assertIsInstance(expression.left, Unary)
        self.assertIsInstance(expression.right, Unary)

    def test_parentheses_override_precedence(self):
        statement = self.parse_one("let result = (2 + 3) * 4")
        expression = statement.initializer
        self.assertEqual(expression.operator, "*")
        self.assertEqual(expression.left.operator, "+")

    def test_array_trailing_comma(self):
        statement = self.parse_one("let values = [1, 2,]")
        self.assertIsInstance(statement.initializer, ArrayLiteral)
        self.assertEqual(len(statement.initializer.elements), 2)

    def test_dictionary_multiline_and_trailing_comma(self):
        statement = self.parse_one('let data = {\n"name": 1,\n"active": true,\n}')
        self.assertIsInstance(statement.initializer, DictionaryLiteral)
        self.assertEqual([key for key, _ in statement.initializer.entries], ["name", "active"])

    def test_function_call_arguments(self):
        statement = self.parse_one("print(add(2, 3))")
        self.assertIsInstance(statement, ExpressionStatement)
        self.assertIsInstance(statement.expression, Call)
        self.assertEqual(statement.expression.name, "print")
        self.assertEqual(statement.expression.arguments[0].name, "add")

    def test_parser_rejects_excessive_expression_nesting(self):
        source = "(" * 500 + "1" + ")" * 500
        with self.assertRaisesRegex(ParseError, "Maximum parser nesting depth exceeded") as caught:
            Parser(Lexer(source).tokenize()).parse()
        self.assertEqual(caught.exception.code, "E0104")

    def test_parser_enforces_total_statement_limit(self):
        with patch("thangix.parser.MAX_STATEMENTS", 1):
            with self.assertRaisesRegex(ParseError, "Program exceeds 1 statement limit") as caught:
                Parser(Lexer("let a = 1\nlet b = 2").tokenize()).parse()
        self.assertEqual(caught.exception.code, "E0105")

    def test_parser_rejects_adjacent_top_level_statements_without_separator(self):
        with self.assertRaises(ParseError) as caught:
            Parser(Lexer("let a = 1 let b = 2").tokenize()).parse()
        self.assertEqual(caught.exception.code, "E0106")

    def test_parser_rejects_adjacent_block_statements_without_separator(self):
        with self.assertRaises(ParseError) as caught:
            Parser(Lexer("if true { let a = 1 print(a) }").tokenize()).parse()
        self.assertEqual(caught.exception.code, "E0106")

    def test_parser_accepts_semicolon_and_newline_separators(self):
        program = Parser(Lexer("let a = 1; let b = 2\nprint(a + b)").tokenize()).parse()
        self.assertEqual(len(program.statements), 3)

    def test_parser_accepts_next_statement_after_closed_block(self):
        program = Parser(Lexer("if true { print(1) } print(2)").tokenize()).parse()
        self.assertEqual(len(program.statements), 2)

    def test_if_without_else_preserves_following_statement_separator(self):
        program = Parser(Lexer("if true { print(1) }\nprint(2)").tokenize()).parse()
        self.assertEqual(len(program.statements), 2)

    def test_else_on_next_line_stays_attached_to_if(self):
        program = Parser(Lexer("if true { print(1) }\nelse { print(2) }\nprint(3)").tokenize()).parse()
        self.assertEqual(len(program.statements), 2)

    def test_else_after_semicolon_is_not_attached_to_if(self):
        with self.assertRaises(ParseError):
            Parser(Lexer("if true {} ; else {}").tokenize()).parse()

    def test_parser_rejects_missing_expression(self):
        with self.assertRaises(ParseError):
            Parser(Lexer("let value =").tokenize()).parse()

    def test_parser_rejects_missing_closing_delimiter(self):
        with self.assertRaises(ParseError):
            Parser(Lexer("print([1, 2)").tokenize()).parse()

    def test_parser_rejects_non_string_dictionary_key(self):
        with self.assertRaises(ParseError):
            Parser(Lexer("let data = {1: \"value\"}").tokenize()).parse()

    def test_nested_if_else_binds_to_nearest_if(self):
        source = """if true {
if false {}
else {}
}
else {}"""
        program = Parser(Lexer(source).tokenize()).parse()
        outer = program.statements[0].statement
        inner = outer.then_branch.statements[0].statement
        self.assertIsInstance(outer, If)
        self.assertIsInstance(inner, If)
        self.assertIsNotNone(inner.else_branch)
        self.assertIsNotNone(outer.else_branch)

    def test_block_headers_accept_newlines_but_reject_semicolons(self):
        valid_sources = (
            "if true\\n{}",
            "while true\\n{}",
            "for item in []\\n{}",
            "fn run()\\n{}",
            "struct Item\\n{}",
            "try\\n{}\\ncatch (error)\\n{}",
        )
        invalid_sources = (
            "if true ; {}",
            "while true ; {}",
            "for item in [] ; {}",
            "fn run() ; {}",
            "struct Item ; {}",
            "try ; {} catch (error) {}",
            "try {} catch (error) ; {}",
        )
        for source in valid_sources:
            with self.subTest(source=source):
                Parser(Lexer(source).tokenize()).parse()
        for source in invalid_sources:
            with self.subTest(source=source):
                with self.assertRaises(ParseError):
                    Parser(Lexer(source).tokenize()).parse()

    def test_try_catch_after_newline_is_accepted(self):
        program = Parser(Lexer("try {}\ncatch (error) {}").tokenize()).parse()
        self.assertIsInstance(program.statements[0].statement, TryCatch)

    def test_catch_after_semicolon_is_rejected(self):
        with self.assertRaises(ParseError):
            Parser(Lexer("try {} ; catch (error) {}").tokenize()).parse()

    def test_nested_try_catch_accepts_blank_lines(self):
        source = """try {
try {}

catch (inner) {}
}

catch (outer) {}"""
        program = Parser(Lexer(source).tokenize()).parse()
        outer = program.statements[0].statement
        inner = outer.try_branch.statements[0].statement
        self.assertIsInstance(outer, TryCatch)
        self.assertIsInstance(inner, TryCatch)

    def test_parser_accepts_adjacent_block_statement_kinds(self):
        source = "if true {} while false {} for item in [] {} fn noop() {} struct Item {} try {} catch (error) {} print(1)"
        program = Parser(Lexer(source).tokenize()).parse()
        self.assertEqual(len(program.statements), 7)

    def test_struct_members_accept_compact_same_line_syntax(self):
        cases = (
            ("struct Item { name age }", ["name", "age"], []),
            ("struct Item { name fn run() {} }", ["name"], ["run"]),
            ("struct Item { fn first() {} fn second() {} }", [], ["first", "second"]),
        )
        for source, expected_fields, expected_methods in cases:
            with self.subTest(source=source):
                program = Parser(Lexer(source).tokenize()).parse()
                statement = program.statements[0].statement
                self.assertEqual(statement.fields, expected_fields)
                self.assertEqual([method.name for method in statement.methods], expected_methods)

    def test_struct_members_accept_newline_and_semicolon_separators(self):
        program = Parser(Lexer("struct Item { name; age\nfn run() {} }").tokenize()).parse()
        statement = program.statements[0].statement
        self.assertEqual(statement.fields, ["name", "age"])
        self.assertEqual([method.name for method in statement.methods], ["run"])


if __name__ == "__main__":
    unittest.main()
