import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from thangix.cli import main


class ThangixV08CliTests(unittest.TestCase):
    def run_cli(self, *arguments):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch("sys.argv", ["thangix", *arguments]):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main()
        return code, stdout.getvalue(), stderr.getvalue()

    def test_v08_flag_runs_module_program(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "math.thx").write_text(
                "module math; export fn add(a: i32, b: i32) -> i32 { return a + b; }",
                encoding="utf-8",
            )
            (root / "main.thx").write_text(
                'module app; use "math.thx"::{ add }; '
                'entry fn main() -> void { output(add(19, 23)); }',
                encoding="utf-8",
            )
            code, stdout, stderr = self.run_cli("--v08", str(root / "main.thx"))
        self.assertEqual(code, 0)
        self.assertEqual(stdout.strip(), "42")
        self.assertEqual(stderr, "")

    def test_default_mode_remains_v07(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.thx"
            path.write_text('print("v0.7")', encoding="utf-8")
            code, stdout, stderr = self.run_cli(str(path))
        self.assertEqual(code, 0)
        self.assertEqual(stdout.strip(), "v0.7")
        self.assertEqual(stderr, "")

    def test_v08_reports_module_errors_without_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.thx"
            path.write_text(
                "module app; entry fn main() -> void { output(missing()); }",
                encoding="utf-8",
            )
            code, stdout, stderr = self.run_cli("--v08", str(path))
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("Thangix v0.8 error:", stderr)
        self.assertNotIn("Traceback", stderr)

    def test_rejects_non_thx_extension(self):
        code, stdout, stderr = self.run_cli("--v08", "program.py")
        self.assertEqual(code, 2)
        self.assertIn(".thx extension", stderr)

    def test_requires_source_file(self):
        with self.assertRaises(SystemExit) as error:
            self.run_cli()
        self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
