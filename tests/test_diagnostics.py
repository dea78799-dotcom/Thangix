import tempfile
import unittest

from thangix.cli import run_source
from thangix.diagnostics import DiagnosticError, format_diagnostic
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
            Lexer(r'print("a\q")').tokenize()
        self.assertEqual(caught.exception.code, "E0003")
        self.assertEqual((caught.exception.line, caught.exception.column), (1, 9))

    def test_parser_error_has_code_and_location(self):
        tokens = Lexer("let value =\n").tokenize()
        with self.assertRaises(ParseError) as caught:
            Parser(tokens).parse()
        self.assertEqual(caught.exception.category, "parser")
        self.assertIsNotNone(caught.exception.line)
        self.assertIsNotNone(caught.exception.column)

    def test_parser_duplicate_parameter_has_explicit_code(self):
        tokens = Lexer("fn test(value, value) {}").tokenize()
        with self.assertRaises(ParseError) as caught:
            Parser(tokens).parse()
        self.assertEqual(caught.exception.code, "E0110")

    def test_unsafe_import_has_specific_diagnostic(self):
        tokens = Lexer('import "../outside.thx"').tokenize()
        with self.assertRaises(ParseError) as caught:
            Parser(tokens).parse()
        self.assertEqual(caught.exception.code, "E0101")

    def test_unknown_standard_module_has_explicit_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("import not_a_real_module")
        self.assertEqual(caught.exception.code, "E2006")

    def test_unknown_standard_library_function_has_explicit_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("import math\nmath.not_a_function()")
        self.assertEqual(caught.exception.code, "E2011")

    def test_standard_library_invalid_input_uses_type_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source('import math\nmath.sqrt("bad")')
        self.assertEqual(caught.exception.code, "E2002")

    def test_standard_library_operation_failure_has_explicit_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("import math\nmath.sqrt(-1)")
        self.assertEqual(caught.exception.code, "E2012")

    def test_standard_library_unknown_api_is_classified_for_all_modules(self):
        cases = (
            "math", "string", "list", "random", "json", "time",
            "collections", "io", "file",
        )
        for module in cases:
            with self.subTest(module=module):
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    run_source(f"import {module}\n{module}.not_a_real_function()")
                self.assertEqual(caught.exception.code, "E2011")
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("import system\nsystem.not_a_real_member")
        self.assertEqual(caught.exception.code, "E2011")
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("import system\nsystem.not_a_function()")
        self.assertEqual(caught.exception.code, "E2011")

    def test_standard_library_invalid_arguments_use_type_code(self):
        cases = (
            'import math\nmath.sqrt("bad")',
            'import string\nstring.upper(1)',
            'import list\nlist.len("bad")',
            "import random\nrandom.randint(1.5, 2)",
            'import json\njson.parse(1)',
            "import collections\ncollections.unique(1)",
            "import io\nio.read_line(42)",
            "import file\nfile.exists(42)",
        )
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    run_source(source)
                self.assertEqual(caught.exception.code, "E2002")

    def test_io_invalid_numeric_input_uses_value_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source('import io\\nio.read_number()', input_fn=lambda _prompt: "not-a-number")
        self.assertEqual(caught.exception.code, "E2002")

    def test_system_module_rejects_function_calls_with_stable_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("import system\\nsystem.version()")
        self.assertEqual(caught.exception.code, "E2011")

    def test_standard_library_argument_count_uses_arity_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("import time\ntime.unix(1)")
        self.assertEqual(caught.exception.code, "E2005")

    def test_standard_library_semantic_errors_have_specific_codes(self):
        cases = (
            ('import string\nstring.split("abc", "")', "E2002"),
            ("import random\nrandom.choice([])", "E2002"),
            ('import json\njson.parse("NaN")', "E2002"),
            ("import list\nlist.pop([])", "E2004"),
            ('import math\nmath.sqrt(-1)', "E2012"),
            ('import file\nfile.write_text("../outside.txt", "x")', "E2012"),
        )
        for source, expected_code in cases:
            with self.subTest(source=source):
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    run_source(source)
                self.assertEqual(caught.exception.code, expected_code)

    def test_io_unavailable_input_uses_operation_code(self):
        def unavailable(_prompt):
            raise EOFError
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source('import io\nio.read_line("Name:")', input_fn=unavailable)
        self.assertEqual(caught.exception.code, "E2012")

    def test_standard_library_error_preserves_hint_and_message(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source('import string\nstring.upper(42)')
        self.assertEqual(str(caught.exception), "string.upper() requires a string")
        self.assertEqual(caught.exception.code, "E2002")
        self.assertTrue(caught.exception.hint)

    def test_runtime_error_has_statement_location(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("let value = 1\nprint(missing)")
        self.assertEqual(caught.exception.code, "E2001")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_nested_function_error_uses_failing_statement_location(self):
        source = "fn fail() {\n  print(missing)\n}\nfail()"
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 3))

    def test_runtime_division_error_has_explicit_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("print(10 / 0)")
        self.assertEqual(caught.exception.code, "E2003")

    def test_runtime_function_arity_error_has_explicit_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("fn add(a, b) { return a + b }\nadd(1)")
        self.assertEqual(caught.exception.code, "E2005")


    def test_runtime_error_families_have_explicit_codes(self):
        cases = (
            ("import unknown_module", "E2006"),
            ("break", "E2009"),
            ("continue", "E2009"),
            ("return 1", "E2009"),
            ('throw "failure"', "E2010"),
            ('let values = {"ok": 1}\nprint(values["missing"])', "E2004"),
            ("struct Item { let name }\nlet item = Item()\nprint(item.missing)", "E2008"),
            ("struct Item {}\nlet item = Item()\nitem.missing()", "E2008"),
            ("let value = 1\nvalue()", "E2001"),
            ("for item in 1 { print(item) }", "E2002"),
            ("pop([])", "E2004"),
        )
        for source, expected_code in cases:
            with self.subTest(source=source):
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    run_source(source)
                self.assertEqual(caught.exception.code, expected_code)

    def test_lexer_eof_unterminated_string_has_explicit_code(self):
        with self.assertRaises(LexerError) as caught:
            Lexer('print("unfinished)').tokenize()
        self.assertEqual(caught.exception.code, "E0002")

    def test_format_includes_excerpt_and_hint(self):
        error = RuntimeErrorThangix("Undefined variable 'score'")
        error.set_location(2, 7)
        rendered = format_diagnostic(error, "let score = 1\nprint(missing)", "main.thx")
        self.assertIn("error[E2001]", rendered)
        self.assertIn("main.thx:2:7", rendered)
        self.assertIn("print(missing)", rendered)
        self.assertIn("^", rendered)
        self.assertIn("hint:", rendered)

    def test_explicit_code_is_independent_of_message_text(self):
        error = DiagnosticError("New wording", code="E7777", hint="Check the input.")
        self.assertEqual(error.code, "E7777")
        self.assertEqual(error.hint, "Check the input.")

    def test_explicit_code_overrides_legacy_classification(self):
        error = RuntimeErrorThangix("Undefined variable 'x'", code="E2998")
        self.assertEqual(error.code, "E2998")

    def test_location_is_not_overwritten(self):
        error = RuntimeErrorThangix("failure", line=3, column=5)
        error.set_location(8, 2)
        self.assertEqual((error.line, error.column), (3, 5))

    def test_out_of_range_source_location_does_not_crash_formatter(self):
        error = RuntimeErrorThangix("failure", line=99, column=500)
        rendered = format_diagnostic(error, "print(1)")
        self.assertIn("<input>:99:500", rendered)
        self.assertIn("hint:", rendered)

    def test_legacy_exception_message_is_preserved(self):
        error = RuntimeErrorThangix("Division or modulo by zero")
        self.assertEqual(str(error), "Division or modulo by zero")
        self.assertEqual(error.code, "E2003")

    def test_caret_expands_tabs_before_error_column(self):
        error = RuntimeErrorThangix("failure", line=1, column=3)
        rendered = format_diagnostic(error, chr(9) + "X")
        self.assertIn("    X", rendered)
        self.assertTrue(rendered.splitlines()[-2].endswith("     ^"))

    def test_caret_accounts_for_wide_unicode_characters(self):
        error = RuntimeErrorThangix("failure", line=1, column=2)
        rendered = format_diagnostic(error, "界x")
        self.assertTrue(rendered.splitlines()[-2].endswith("   ^"))

    def test_caret_ignores_combining_unicode_marks(self):
        error = RuntimeErrorThangix("failure", line=1, column=3)
        rendered = format_diagnostic(error, "e\u0301x")
        self.assertTrue(rendered.splitlines()[-2].endswith("  ^"))

    def test_caret_is_clamped_to_source_line(self):
        error = RuntimeErrorThangix("failure", line=1, column=500)
        rendered = format_diagnostic(error, "x")
        self.assertTrue(rendered.splitlines()[-2].endswith("  ^"))


if __name__ == "__main__":
    unittest.main()
