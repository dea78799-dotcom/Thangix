import tempfile
import unittest
from pathlib import Path

from thangix.cli import run_source
from thangix.parser import ParseError
from thangix.runtime import RuntimeErrorThangix


class ImportAndFileSecurityTests(unittest.TestCase):
    def execute(self, source, file_root=None):
        run_source(source, output=lambda value: None, file_root=file_root)

    def test_import_rejects_file_paths(self):
        for source in ('import "outside.thx"', 'import "../outside.thx"'):
            with self.subTest(source=source):
                with self.assertRaises(ParseError) as caught:
                    self.execute(source)
                self.assertEqual(caught.exception.code, "E0101")

    def test_import_rejects_untrusted_module_names(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Unknown standard module"):
            self.execute("import os")

    def test_file_rejects_windows_absolute_path_on_every_platform(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.exists("C:\\\\outside.txt")', file_root=directory)

    def test_file_rejects_windows_drive_relative_path_on_every_platform(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.exists("C:outside.txt")', file_root=directory)

    def test_file_rejects_unc_path_on_every_platform(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.exists("\\\\\\\\server\\\\share\\\\outside.txt")', file_root=directory)

    def test_file_rejects_windows_parent_traversal_on_every_platform(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.exists("..\\\\outside.txt")', file_root=directory)

    def test_file_rejects_posix_absolute_path(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.exists("/etc/passwd")', file_root=directory)

    def test_file_rejects_symlinked_data_root(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            outside = base / "outside"
            outside.mkdir()
            (base / ".thangix_data").symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(RuntimeErrorThangix, "symbolic link"):
                self.execute('import file\nfile.exists("note.txt")', file_root=directory)

    def test_file_rejects_nested_symlink_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / "outside"
            outside.mkdir()
            (outside / "secret.txt").write_text("protected", encoding="utf-8")
            data = root / ".thangix_data"
            data.mkdir()
            try:
                (data / "nested").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symbolic links are unavailable on this platform")

            with self.assertRaisesRegex(RuntimeErrorThangix, "symbolic links"):
                self.execute('import file\nfile.read_text("nested/secret.txt")', file_root=directory)

    def test_file_write_and_read_stay_inside_data_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            self.execute(
                'import file\nfile.write_text("note.txt", "safe")\n'
                'let content = file.read_text("note.txt")\nprint(content)',
                file_root=directory,
            )
            self.assertEqual(
                (Path(directory) / ".thangix_data" / "note.txt").read_text(encoding="utf-8"),
                "safe",
            )

    def test_file_rejects_oversized_write(self):
        with tempfile.TemporaryDirectory() as directory:
            source = 'import file\nfile.write_text("large.txt", "' + ("x" * 1_000_001) + '")'
            with self.assertRaisesRegex(RuntimeErrorThangix, "1 MB limit"):
                self.execute(source, file_root=directory)


if __name__ == "__main__":
    unittest.main()
