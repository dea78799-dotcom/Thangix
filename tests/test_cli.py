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
                result, _, stderr = self.invoke([str(path)])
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

    def test_native_build_compiles_supported_expression_and_passes_thxb_to_backend(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "answer.thx"
            output = Path(directory) / "answer.o"
            source.write_text("40 + 2 * 1\n", encoding="utf-8")
            with patch("thangix.cli.subprocess.run") as run:
                run.return_value.returncode = 0
                run.return_value.stderr = b""
                result, stdout, stderr = self.invoke([
                    str(source), "--emit-native", "--output", str(output),
                    "--target", "x86_64-unknown-linux-gnu",
                ])
        self.assertEqual(result, 0)
        self.assertIn("Native object written", stdout)
        self.assertEqual(stderr, "")
        args = run.call_args.args[0]
        self.assertEqual(args[0], "thangix-native")
        self.assertEqual(args[1:], [
            "--output", str(output), "--target", "x86_64-unknown-linux-gnu",
        ])
        bytecode = run.call_args.kwargs["input"]
        self.assertEqual(bytecode[:4], b"THXB")
        self.assertEqual(run.call_args.kwargs["capture_output"], True)
        self.assertEqual(run.call_args.kwargs["timeout"], 120)

    def test_native_build_encodes_multiple_statements_and_local_variables(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "locals.thx"
            output = Path(directory) / "locals.o"
            source.write_text("let total = 40\\ntotal = total + 2\\ntotal * 1\\n", encoding="utf-8")
            with patch("thangix.cli.subprocess.run") as run:
                run.return_value.returncode = 0
                run.return_value.stderr = b""
                result, _, stderr = self.invoke([
                    str(source), "--emit-native", "--output", str(output),
                ])
        self.assertEqual(result, 0)
        self.assertEqual(stderr, "")
        bytecode = run.call_args.kwargs["input"]
        self.assertEqual(bytecode[:4], b"THXB")
        self.assertEqual(int.from_bytes(bytecode[12:16], "little"), 1)
        opcodes = [bytecode[offset] for offset in range(16, len(bytecode), 9)]
        self.assertIn(0x03, opcodes)
        self.assertIn(0x04, opcodes)

    def test_native_build_rejects_unsupported_source_without_invoking_backend(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "unsupported.thx"
            output = Path(directory) / "unsupported.o"
            source.write_text('print("not supported by native v1")\n', encoding="utf-8")
            with patch("thangix.cli.subprocess.run") as run:
                result, _, stderr = self.invoke([
                    str(source), "--emit-native", "--output", str(output),
                ])
        self.assertEqual(result, 1)
        self.assertIn("error[E4007]", stderr)
        run.assert_not_called()
        self.assertFalse(output.exists())

    def test_native_build_requires_output_path(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "answer.thx"
            source.write_text("42\n", encoding="utf-8")
            result, _, stderr = self.invoke([str(source), "--emit-native"])
        self.assertEqual(result, 1)
        self.assertIn("error[E4007]", stderr)

    def test_native_build_reports_missing_backend_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "answer.thx"
            output = Path(directory) / "answer.o"
            source.write_text("42\n", encoding="utf-8")
            with patch("thangix.cli.subprocess.run", side_effect=FileNotFoundError):
                result, _, stderr = self.invoke([
                    str(source), "--emit-native", "--output", str(output),
                ])
        self.assertEqual(result, 1)
        self.assertIn("error[E4008]", stderr)
        self.assertIn("thangix-native", stderr)

    def test_valid_source_file_runs_successfully(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "hello.thx"
            path.write_text('print("hello")\n', encoding="utf-8")
            result, stdout, stderr = self.invoke([str(path)])
        self.assertEqual(result, 0)
        self.assertEqual(stdout, "hello\n")
        self.assertEqual(stderr, "")


if __name__ == "__main__":
    unittest.main()
