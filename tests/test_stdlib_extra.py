import unittest
from pathlib import Path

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


    def test_regex_matching_search_find_all_and_replace(self):
        output = self.execute(
            'import regex\n'
            'print(regex.is_match("^Thangix$", "Thangix"))\n'
            'print(regex.search("([A-Z][a-z]+)", "hello Thangix")["match"])\n'
            'print(regex.find_all("[0-9]+", "a12b34")[0])\n'
            'print(regex.find_all("[0-9]+", "a12b34")[1])\n'
            'print(regex.replace("[0-9]+", "a12b34", "X"))'
        )
        self.assertEqual(output, ["true", "Thangix", "12", "34", "aXbX"])

    def test_regex_rejects_unsafe_quantifier_combinations(self):
        for pattern in ("(a+)+", "a*a*", "(a|aa)*"):
            with self.subTest(pattern=pattern), self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute(f'import regex\nregex.is_match("{pattern}", "aaaa")')
            self.assertEqual(caught.exception.code, "E3004")

    def test_regex_rejects_backreferences_and_special_groups(self):
        for pattern in (r"(a)\1", "(?=a)a"):
            with self.subTest(pattern=pattern), self.assertRaises(RuntimeErrorThangix) as caught:
                escaped = pattern.replace("\\", "\\\\").replace('"', '\\"')
                source = 'import regex\nregex.is_match("' + escaped + '", "a")'
                self.execute(source)
            self.assertEqual(caught.exception.code, "E3004")

    def test_regex_enforces_pattern_and_text_limits(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import regex\nregex.is_match("' + ("a" * 257) + '", "a")')
        self.assertEqual(caught.exception.code, "E3009")
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import regex\nregex.is_match("a", "' + ("a" * 2049) + '")')
        self.assertEqual(caught.exception.code, "E3009")

    def test_regex_rejects_invalid_patterns_with_value_error_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import regex\nregex.is_match("[", "a")')
        self.assertEqual(caught.exception.code, "E3004")


    def test_extended_standard_library_example_runs(self):
        example = Path(__file__).resolve().parents[1] / "examples" / "stdlib_extended.thx"
        output = []
        run_source(example.read_text(encoding="utf-8"), output=output.append)
        self.assertEqual(
            output,
            [
                "Rows: 3",
                "First name: Ada",
                "CSV path: data/scores.csv",
                "Name valid: true",
                "Updated: score=done",
            ],
        )


if __name__ == "__main__":
    unittest.main()
