import tempfile
import unittest
from pathlib import Path

from thangix.cli import run_source
from thangix.parser import ParseError
from thangix.runtime import RuntimeErrorThangix


class ImportAndFileSecurityTests(unittest.TestCase):
    def execute(self, source, file_root=None):
        run_source(source, output=lambda value: None, file_root=file_root)

    def test_import_rejects_windows_absolute_path(self):
        with self.assertRaises(ParseError) as caught:
            self.execute('import "C:\\\\outside.thx"')
        self.assertEqual(caught.exception.code, "E0101")

    def test_file_rejects_windows_drive_path_on_every_platform(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.exists("C:\\\\outside.txt")', file_root=directory)

    def test_file_rejects_windows_parent_traversal_on_every_platform(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.exists("..\\\\outside.txt")', file_root=directory)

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


if __name__ == "__main__":
    unittest.main()
