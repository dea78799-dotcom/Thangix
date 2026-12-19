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

    def test_runtime_error_has_statement_location(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("let value = 1\nprint(missing)")
        self.assertEqual(caught.exception.code, "E2001")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_nested_block_error_uses_failing_statement_location(self):
        source = (
            "if true {\\n"
            "  if true {\\n"
            "    print(missing)\\n"
            "  }\\n"
            "}\\n"
        )
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)
        self.assertEqual(caught.exception.code, "E2001")
        self.assertEqual((caught.exception.line, caught.exception.column), (3, 5))

    def test_nested_function_error_uses_failing_statement_location(self):
        source = "fn fail() {\n  print(missing)\n}\nfail()"
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 3))

    def test_nested_runtime_error_includes_language_call_stack(self):
        source = (
            "fn inner() {\n"
            "  print(missing)\n"
            "}\n"
            "fn outer() {\n"
            "  inner()\n"
            "}\n"
            "outer()"
        )
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)

        self.assertEqual(
            caught.exception.stack_trace,
            [("inner", 5, 3), ("outer", 7, 1)],
        )
        rendered = format_diagnostic(caught.exception, source, "main.thx")
        self.assertIn("stack trace:", rendered)
        self.assertIn("at inner (main.thx:5:3)", rendered)
        self.assertIn("at outer (main.thx:7:1)", rendered)

    def test_struct_method_error_includes_qualified_call_frame(self):
        source = (
            "struct Worker {\n"
            "  fn run() {\n"
            "    print(missing)\n"
            "  }\n"
            "}\n"
            "let worker = Worker()\n"
            "worker.run()"
        )
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)

        self.assertEqual(caught.exception.stack_trace, [("Worker.run", 7, 1)])

    def test_caught_error_does_not_leak_frames_into_later_failure(self):
        source = (
            "fn fail() { print(missing) }\n"
            "fn recover() { try { fail() } catch (error) { print(\"caught\") } }\n"
            "recover()\n"
            "fail()"
        )
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)

        self.assertEqual(caught.exception.stack_trace, [("fail", 4, 1)])

    def test_uncaught_throw_preserves_origin_and_call_stack(self):
        source = (
            "fn inner() {\n"
            "  throw \"boom\"\n"
            "}\n"
            "fn outer() {\n"
            "  inner()\n"
            "}\n"
            "outer()"
        )
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)

        self.assertEqual(caught.exception.code, "E2010")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 3))
        self.assertEqual(
            caught.exception.stack_trace,
            [("inner", 5, 3), ("outer", 7, 1)],
        )

    def test_top_level_runtime_error_has_no_call_stack(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("print(missing)")
        self.assertEqual(caught.exception.stack_trace, [])

    def test_undefined_variable_suggests_visible_identifier(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("let score = 10\nprint(socre)")
        self.assertEqual(caught.exception.code, "E2001")
        self.assertEqual(caught.exception.suggestion, "score")
        rendered = format_diagnostic(caught.exception, "let score = 10\nprint(socre)")
        self.assertIn("Did you mean 'score'?", rendered)

    def test_local_variable_suggestion_uses_enclosing_scopes(self):
        source = "fn calculate() { let amount = 5; print(amout) }\ncalculate()"
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)
        self.assertEqual(caught.exception.suggestion, "amount")

    def test_unknown_builtin_call_suggests_builtin_name(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source('pritn("hello")')
        self.assertEqual(caught.exception.suggestion, "print")

    def test_undefined_assignment_suggests_visible_identifier(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("let total = 1\ntotla = 2")
        self.assertEqual(caught.exception.suggestion, "total")

    def test_undefined_struct_property_suggests_existing_field(self):
        source = "struct Item { name }\nlet item = Item()\nprint(item.nmae)"
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)
        self.assertEqual(caught.exception.code, "E2008")
        self.assertEqual(caught.exception.suggestion, "name")

    def test_undefined_struct_method_suggests_existing_method(self):
        source = (
            "struct Worker {\n"
            "  fn execute() {}\n"
            "}\n"
            "let worker = Worker()\n"
            "worker.exectue()"
        )
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source)
        self.assertEqual(caught.exception.code, "E2008")
        self.assertEqual(caught.exception.suggestion, "execute")

    def test_unrelated_identifier_does_not_receive_false_suggestion(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("let score = 10\nprint(unknown_xyz)")
        self.assertIsNone(caught.exception.suggestion)

    def test_ambiguous_identifier_does_not_receive_false_suggestion(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source("let cat = 1\nlet car = 2\nprint(ca)")
        self.assertIsNone(caught.exception.suggestion)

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
