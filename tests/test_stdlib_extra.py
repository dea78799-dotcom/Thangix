import unittest

from thangix.cli import run_source
from thangix.runtime import RuntimeErrorThangix


class PathCsvTests(unittest.TestCase):
    def execute(self, source):
        output = []
        run_source(source, output=output.append)
        return output

    def test_path_helpers_use_portable_slash_semantics(self):
        output = self.execute(
            'import path\n'
            'print(path.join("docs", "api", "..", "guide.md"))\n'
            'print(path.basename("docs/guide.md"))\n'
            'print(path.dirname("docs/guide.md"))\n'
            'print(path.extname("archive.tar.gz"))\n'
            'print(path.normalize("docs//./guide.md"))\n'
            'print(path.is_absolute("/tmp/file"))'
        )
        self.assertEqual(output, ["docs/guide.md", "guide.md", "docs", ".gz", "docs/guide.md", "true"])

    def test_path_join_does_not_bypass_file_sandbox(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute(
                'import path\nimport file\n'
                'file.write_text(path.join("..", "outside.txt"), "blocked")'
            )
        self.assertEqual(caught.exception.code, "E3007")

    def test_path_rejects_wrong_types_and_excessive_arguments(self):
        cases = (
            'import path\npath.basename(42)',
            'import path\npath.join("a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m", "n", "o", "p", "q")',
        )
        for source in cases:
            with self.subTest(source=source), self.assertRaises(RuntimeErrorThangix):
                self.execute(source)

    def test_csv_parse_and_stringify_round_trip(self):
        output = self.execute(
            'import csv\n'
            'let rows = csv.parse("name,score\\nAda,10\\nLin,12")\n'
            'print(rows[1][0])\n'
            'print(csv.stringify(rows))'
        )
        self.assertEqual(output, ["Ada", "name,score\nAda,10\nLin,12\n"])

    def test_csv_quotes_commas_quotes_and_newlines(self):
        output = self.execute(
            'import csv\n'
            'let rows = [["name", "note"], ["Ada", "hello, \\"world\\"\\nnext"]]\n'
            'let text = csv.stringify(rows)\n'
            'let parsed = csv.parse(text)\n'
            'print(parsed[1][1])'
        )
        self.assertEqual(output, ['hello, "world"\nnext'])

    def test_csv_rejects_non_string_cells(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import csv\ncsv.stringify([[1, 2]])')
        self.assertEqual(caught.exception.code, "E3003")

    def test_csv_rejects_invalid_delimiter(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import csv\ncsv.parse("a,b", "::")')
        self.assertEqual(caught.exception.code, "E3004")

    def test_csv_rejects_malformed_quoted_input(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import csv\ncsv.parse("\\"unfinished")')
        self.assertEqual(caught.exception.code, "E3006")


if __name__ == "__main__":
    unittest.main()
