import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from thangix import __version__
from thangix.cli import main


class CLIDiagnosticsTests(unittest.TestCase):
    def invoke(self, arguments):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = main(arguments)
        return result, stdout.getvalue(), stderr.getvalue()

    def test_version_option(self):
        with self.assertRaises(SystemExit) as caught:
            with redirect_stdout(io.StringIO()) as output:
                main(["--version"])
        self.assertEqual(caught.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), f"thangix {__version__}")

    def test_missing_source_file_has_cli_diagnostic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.thx"
            result, _, stderr = self.invoke([str(path)])
        self.assertEqual(result, 1)
        self.assertIn("error[E4001]", stderr)
        self.assertIn("Check the path and file name", stderr)

    def test_permission_error_has_cli_diagnostic(self):
        with patch.object(Path, "stat", side_effect=PermissionError):
            result, _, stderr = self.invoke(["restricted.thx"])
        self.assertEqual(result, 1)
        self.assertIn("error[E4002]", stderr)
        self.assertIn("Permission denied", stderr)

    def test_other_read_error_has_cli_diagnostic(self):
        with patch.object(Path, "stat", side_effect=OSError):
            result, _, stderr = self.invoke(["unreadable.thx"])
        self.assertEqual(result, 1)
        self.assertIn("error[E4003]", stderr)

    def test_oversized_source_file_is_rejected_before_reading(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.thx"
            path.write_bytes(b"12345")
            with patch("thangix.cli.MAX_SOURCE_SIZE", 4):
                result, _, stderr = self.invoke(["check", str(path)])
        self.assertEqual(result, 1)
        self.assertIn("error[E4006]", stderr)
        self.assertIn("byte limit", stderr)

    def test_invalid_utf8_has_cli_diagnostic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.thx"
            path.write_bytes(b"print(\xff)")
            result, _, stderr = self.invoke([str(path)])
        self.assertEqual(result, 1)
        self.assertIn("error[E4004]", stderr)
        self.assertIn("UTF-8", stderr)

    def test_wrong_extension_has_cli_diagnostic(self):
        result, _, stderr = self.invoke(["program.py"])
        self.assertEqual(result, 1)
        self.assertIn("error[E4005]", stderr)
        self.assertIn(".thx extension", stderr)

    def test_runtime_error_uses_shared_diagnostic_formatter(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.thx"
            path.write_text("print(missing)\n", encoding="utf-8")
            result, _, stderr = self.invoke([str(path)])
        self.assertEqual(result, 1)
        self.assertIn("error[E2001]", stderr)
        self.assertIn("broken.thx:1:1", stderr)
        self.assertIn("print(missing)", stderr)
        self.assertIn("hint:", stderr)

    def test_check_command_validates_without_executing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "valid.thx"
            path.write_text('import file\nfile.write_text("marker", "not executed")', encoding="utf-8")
            result, stdout, stderr = self.invoke(["check", str(path)])
            self.assertEqual(result, 0)
            self.assertIn("OK:", stdout)
            self.assertEqual(stderr, "")
            self.assertFalse((Path(directory) / ".thangix_data" / "marker").exists())

    def test_check_command_reports_semantic_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.thx"
            path.write_text("print(missing)", encoding="utf-8")
            result, _, stderr = self.invoke(["check", str(path)])
        self.assertEqual(result, 1)
        self.assertIn("error[E5001]", stderr)
        self.assertIn("Undefined name 'missing'", stderr)

    def test_check_command_reports_expression_type_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "type_error.thx"
            path.write_text('let value = 1 + "text"\n', encoding="utf-8")
            result, _, stderr = self.invoke(["check", str(path)])
        self.assertEqual(result, 1)
        self.assertIn("error[E5101]", stderr)
        self.assertIn("type_error.thx:1:1", stderr)
        self.assertIn("Operator '+'", stderr)

    def test_check_command_reports_invalid_index_types(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "index_error.thx"
            path.write_text('let values = [1]\nlet item = values["zero"]\n', encoding="utf-8")
            result, _, stderr = self.invoke(["check", str(path)])
        self.assertEqual(result, 1)
        self.assertIn("error[E5102]", stderr)
        self.assertIn("index_error.thx:2:1", stderr)
        self.assertIn("Index must be Int", stderr)

    def test_valid_source_file_runs_successfully(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "hello.thx"
            path.write_text('print("hello")\n', encoding="utf-8")
            result, stdout, stderr = self.invoke([str(path)])
        self.assertEqual(result, 0)
        self.assertEqual(stdout, "hello\n")
        self.assertEqual(stderr, "")


    def test_check_command_runs_semantic_analysis_before_type_analysis(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ordering.thx"
            path.write_text('let value = missing + "text"\n', encoding="utf-8")
            result, _, stderr = self.invoke(["check", str(path)])
        self.assertEqual(result, 1)
        self.assertIn("error[E5001]", stderr)
        self.assertNotIn("error[E5101]", stderr)

    def test_check_command_never_enters_runtime_execution_path(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "static_only.thx"
            path.write_text(
                'print("must not execute")\\n'
                'import io\\nio.print("must not execute")\\n'
                'import file\\nfile.write_text("marker", "not executed")\\n'
                'import language\\nlanguage.translate("hello", "vi")',
                encoding="utf-8",
            )
            with patch("thangix.cli.run_source", side_effect=AssertionError("runtime path invoked")):
                with patch("thangix.cli.Interpreter.run", side_effect=AssertionError("interpreter invoked")):
                    with patch(
                        "thangix.runtime.Interpreter.evaluate",
                        side_effect=AssertionError("runtime expression evaluation invoked"),
                    ):
                        with patch(
                            "thangix.stdlib.StandardModule.call",
                            side_effect=AssertionError("standard-library operation invoked"),
                        ):
                            result, stdout, stderr = self.invoke(["check", str(path)])
        self.assertEqual(result, 0)
        self.assertIn("OK:", stdout)
        self.assertEqual(stderr, "")
        self.assertFalse((Path(directory) / ".thangix_data" / "marker").exists())

if __name__ == "__main__":
    unittest.main()
