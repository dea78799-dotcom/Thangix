import unittest

from thangix.cli import run_source
from thangix.diagnostics import format_diagnostic
from thangix.lexer import Lexer, LexerError
from thangix.parser import ParseError, Parser
from thangix.runtime import RuntimeErrorThangix


class DiagnosticsTests(unittest.TestCase):
    def test_lexer_unexpected_character_has_code_and_location(self):
        with self.assertRaises(LexerError) as caught:
            Lexer("let value = @").tokenize()
        self.assertEqual(caught.exception.code, "E0001")
        self.assertEqual((caught.exception.line, caught.exception.column), (1, 13))

    def test_lexer_unterminated_string_has_code_and_location(self):
        with self.assertRaises(LexerError) as caught:
            Lexer('print("hello)').tokenize()
        self.assertEqual(caught.exception.code, "E0002")
        self.assertEqual((caught.exception.line, caught.exception.column), (1, 7))

    def test_lexer_invalid_escape_points_to_escape(self):
        with self.assertRaises(LexerError) as caught:
            Lexer('print("a' + chr(92) + 'q")').tokenize()
        self.assertEqual(caught.exception.code, "E0003")
        self.assertEqual((caught.exception.line, caught.exception.column), (1, 9))

    def test_parser_error_has_code_and_location(self):
        tokens = Lexer("let value =" + chr(10)).tokenize()
        with self.assertRaises(ParseError) as caught:
            Parser(tokens).parse()
        self.assertEqual(caught.exception.category, "parser")
        self.assertIsNotNone(caught.exception.line)
        self.assertIsNotNone(caught.exception.column)

    def test_unsafe_import_has_specific_diagnostic(self):
        tokens = Lexer('import "../outside.thx"').tokenize()
        with self.assertRaises(ParseError) as caught:
            Parser(tokens).parse()
        self.assertEqual(caught.exception.code, "E0101")

    def test_runtime_error_has_statement_location(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("let value = 1" + chr(10) + "print(missing)")
        self.assertEqual(caught.exception.code, "E2001")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_nested_function_error_uses_failing_statement_location(self):
        source = "fn fail() {" + chr(10) + "  print(missing)" + chr(10) + "}" + chr(10) + "fail()"
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 3))

    def test_format_includes_excerpt_and_hint(self):
        error = RuntimeErrorThangix("Undefined variable 'score'")
        error.set_location(2, 7)
        rendered = format_diagnostic(error, "let score = 1" + chr(10) + "print(missing)", "main.thx")
        self.assertIn("error[E2001]", rendered)
        self.assertIn("main.thx:2:7", rendered)
        self.assertIn("print(missing)", rendered)
        self.assertIn("^", rendered)
        self.assertIn("hint:", rendered)

    def test_legacy_exception_message_is_preserved(self):
        error = RuntimeErrorThangix("Division or modulo by zero")
        self.assertEqual(str(error), "Division or modulo by zero")
        self.assertEqual(error.code, "E2003")

    def test_explicit_diagnostic_code_overrides_legacy_message_classification(self):
        error = RuntimeErrorThangix("custom message", code="E2998", hint="Use a supported value.")
        self.assertEqual(error.code, "E2998")
        self.assertEqual(error.hint, "Use a supported value.")

    def test_caret_accounts_for_tabs(self):
        error = RuntimeErrorThangix("problem", line=1, column=3)
        rendered = format_diagnostic(error, chr(9) + "X")
        self.assertIn("    X", rendered)
        self.assertTrue(rendered.splitlines()[-2].endswith("     ^"))

    def test_caret_accounts_for_wide_unicode_characters(self):
        error = RuntimeErrorThangix("problem", line=1, column=2)
        rendered = format_diagnostic(error, "界x")
        self.assertIn("界x", rendered)
        self.assertTrue(rendered.splitlines()[-2].endswith("   ^"))

    def test_location_outside_source_does_not_crash(self):
        error = RuntimeErrorThangix("problem", line=99, column=1)
        rendered = format_diagnostic(error, "one line")
        self.assertIn("<input>:99:1", rendered)
        self.assertIn("hint:", rendered)


if __name__ == "__main__":
    unittest.main()
