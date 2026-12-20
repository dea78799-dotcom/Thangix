import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from thangix.cli import run_source
from thangix.parser import ParseError
from thangix.runtime import RuntimeErrorThangix
from thangix.stdlib import UnsupportedLanguageError, _language_country, _language_tag, _language_timezone


class StandardLibraryTests(unittest.TestCase):
    def execute(self, source, input_fn=input, file_root=None, language_provider=None):
        output = []
        run_source(source, output.append, input_fn=input_fn, file_root=file_root, language_provider=language_provider)
        return output

    def test_math_module(self):
        self.assertEqual(self.execute("import math\nprint(math.sqrt(81))\nprint(math.pi > 3.0)"), ["9.0", "true"])


    def test_math_domain_errors_are_normalized(self):
        cases = (
            "import math\nmath.sqrt(-1)",
            "import math\nmath.pow(0, -1)",
        )
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaisesRegex(
                    RuntimeErrorThangix,
                    "invalid operation for the supplied arguments",
                ):
                    self.execute(source)

    def test_string_module(self):
        self.assertEqual(
            self.execute('import string\nprint(string.upper("Thangix"))\nprint(string.split("a,b", ","))\nprint(string.join("-", ["a", "b"]))'),
            ["THANGIX", "[a, b]", "a-b"],
        )

    def test_list_module_mutates_array(self):
        self.assertEqual(
            self.execute("import list\nlet values = [3, 1]\nlist.push(values, 2)\nlist.sort(values)\nprint(values)\nprint(list.pop(values))"),
            ["[1, 2, 3]", "3"],
        )

    def test_random_module(self):
        self.assertEqual(self.execute("import random\nprint(random.randint(4, 4))"), ["4"])

    def test_json_module(self):
        self.assertEqual(
            self.execute('import json\nprint(json.stringify([1, "ok", true]))\nprint(json.parse("[1,2]"))'),
            ['[1,"ok",true]', "[1, 2]"],
        )

    def test_json_rejects_excessive_nesting(self):
        nested = "[" * 10000 + "0" + "]" * 10000
        source = 'import json\njson.parse("' + nested + '")'
        with self.assertRaisesRegex(RuntimeErrorThangix, "invalid JSON"):
            self.execute(source)

    def test_json_rejects_circular_values_cleanly(self):
        source = "import json\nlet values = []\npush(values, values)\njson.stringify(values)"
        with self.assertRaisesRegex(RuntimeErrorThangix, "unsupported value"):
            self.execute(source)

    def test_time_module(self):
        self.assertEqual(self.execute("import time\nprint(time.unix() > 0)\nprint(time.unix_ms() > 0)\nprint(time.iso() != null)"), ["true", "true", "true"])

    def test_collections_module(self):
        self.assertEqual(
            self.execute("import collections\nprint(collections.unique([1, 2, 1, 3]))\nprint(collections.count([1, 2, 1], 1))"),
            ["[1, 2, 3]", "2"],
        )

    def test_system_module_constants(self):
        self.assertEqual(self.execute('import system\nprint(system.name != "")\nprint(system.version != "")'), ["true", "true"])


    def test_language_detection_catalog_and_normalization(self):
        output = self.execute(
            'import language\n'
            'let result = language.detect("Xin chào thế giới")\n'
            'print(result["code"])\n'
            'print(result["language"])\n'
            'print(result["confidence"] > 0.5)\n'
            'print(language.normalize("é", "NFC") == "é")\n'
            'let items = language.languages()\n'
            'print(items[0]["code"] != "")'
        )
        self.assertEqual(output, ["vi", "Vietnamese", "true", "true", "true"])


    def test_language_detection_returns_unknown_for_ambiguous_input(self):
        output = self.execute(
            'import language\n'
            'let result = language.detect("12345")\n'
            'print(result["language"])\n'
            'print(result["code"] == null)\n'
            'print(result["confidence"] == 0.0)'
        )
        self.assertEqual(output, ["Unknown", "true", "true"])

    def test_language_detects_non_latin_scripts(self):
        cases = (
            ('こんにちは世界', "ja"),
            ('안녕하세요 세계', "ko"),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                result = self.execute(
                    'import language\n'
                    f'let result = language.detect("{text}")\n'
                    'print(result["code"])'
                )
                self.assertEqual(result, [expected])

        ambiguous = ('你好世界', 'Привет мир', 'مرحبا بالعالم', 'नमस्ते दुनिया')
        for text in ambiguous:
            with self.subTest(ambiguous_script=text):
                result = self.execute(
                    'import language\n'
                    f'let result = language.detect("{text}")\n'
                    'print(result["code"] == null)'
                )
                self.assertEqual(result, ["true"])

    def test_language_detection_does_not_mistake_common_accents_for_vietnamese(self):
        for text in ("café déjà vu", "élève très calme"):
            with self.subTest(text=text):
                result = self.execute(
                    'import language\n'
                    f'let result = language.detect("{text}")\n'
                    'print(result["code"] == null or result["code"] != "vi")'
                )
                self.assertEqual(result, ["true"])

        result = self.execute(
            'import language\n'
            'let result = language.detect("đây là tiếng Việt")\n'
            'print(result["code"])'
        )
        self.assertEqual(result, ["vi"])

    def test_language_detection_ignores_sparse_foreign_scripts(self):
        cases = (
            ("This is a test α", "el"),
            ("This is a test αβ", "el"),
            ("This is a test あ", "ja"),
        )
        for text, incorrect_code in cases:
            with self.subTest(text=text):
                output = self.execute(
                    'import language\n'
                    f'let result = language.detect("{text}")\n'
                    f'print(result["code"] != "{incorrect_code}")'
                )
                self.assertEqual(output, ["true"])

    def test_language_tags_accept_valid_bcp47_structures(self):
        cases = {
            "zh-cmn-Hans-CN": "zh-cmn-Hans-CN",
            "en-US-u-ca-gregory": "en-US-u-ca-gregory",
            "de-CH-1901": "de-CH-1901",
            "en-x-private": "en-x-private",
            "x-private": "x-private",
            "en-GB-oed": "en-GB-oed",
            "i-klingon": "i-klingon",
            "abcdefgh": "abcdefgh",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(_language_tag(value), expected)

    def test_language_detection_handles_japanese_han_and_kana_together(self):
        output = self.execute(
            'import language\n'
            'let result = language.detect("漢字かな")\n'
            'print(result["code"])'
        )
        self.assertEqual(output, ["ja"])

    def test_language_tags_reject_invalid_bcp47_structures(self):
        for value in ("en-US-GB", "en-a", "en-x", "en-abcde-abcde", "en-u-ca-u-nu"):
            with self.subTest(value=value):
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    self.execute(f'import language\nlanguage.translate("hello", "{value}")')
                self.assertEqual(caught.exception.code, "E3014")

    def test_locale_derived_country_has_no_geographic_confidence(self):
        with patch.dict(os.environ, {"LC_ALL": "en_US.UTF-8"}):
            country = _language_country()
        self.assertEqual(country["code"], "US")
        self.assertEqual(country["source"], "locale")
        self.assertEqual(country["confidence"], 0.0)

    def test_translation_provider_can_report_unsupported_language(self):
        def provider(text, source_code, target_code):
            raise UnsupportedLanguageError("unsupported")

        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute(
                'import language\nlanguage.translate("Hello", "vi")',
                language_provider=provider,
            )
        self.assertEqual(caught.exception.code, "E3013")

    def test_language_timezone_falls_back_for_invalid_zoneinfo_key(self):
        with patch.dict(os.environ, {"TZ": "/invalid/timezone/path"}):
            result = _language_timezone()
        self.assertIn(result["source"], ("system", "unknown"))
        self.assertIn("utc_offset_minutes", result)
        self.assertIn("is_dst", result)

    def test_language_locale_timezone_and_country_shapes(self):
        output = self.execute(
            'import language\n'
            'let current = language.locale()\n'
            'let zone = language.timezone()\n'
            'let country = language.country()\n'
            'print(current["source"] != "")\n'
            'print(zone["source"] != "")\n'
            'print(country["confidence"] >= 0.0 and country["confidence"] <= 1.0)'
        )
        self.assertEqual(output, ["true", "true", "true"])

    def test_language_translation_requires_configured_provider(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import language\nlanguage.translate("Hello world", "vi")')
        self.assertEqual(caught.exception.code, "E3010")

    def test_language_translation_uses_host_provider(self):
        def provider(text, source_code, target_code):
            self.assertEqual(text, "Hello world")
            self.assertEqual(source_code, "en")
            self.assertEqual(target_code, "vi")
            return "Xin chào thế giới"

        output = self.execute(
            'import language\n'
            'let result = language.translate("Hello world", "vi")\n'
            'print(result["text"])\n'
            'print(result["source_code"])\n'
            'print(result["target_code"])\n'
            'print(result["provider"] != "")',
            language_provider=provider,
        )
        self.assertEqual(output, ["Xin chào thế giới", "en", "vi", "true"])

    def test_language_translation_provider_failures_are_normalized(self):
        def timeout_provider(text, source_code, target_code):
            raise TimeoutError()

        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute(
                'import language\nlanguage.translate("Hello world", "vi")',
                language_provider=timeout_provider,
            )
        self.assertEqual(caught.exception.code, "E3011")

        def invalid_provider(text, source_code, target_code):
            return 123

        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute(
                'import language\nlanguage.translate("Hello world", "vi")',
                language_provider=invalid_provider,
            )
        self.assertEqual(caught.exception.code, "E3012")

    def test_language_rejects_unsupported_target_and_invalid_normalization(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import language\nlanguage.translate("Hello", "xx")', language_provider=lambda *args: "x")
        self.assertEqual(caught.exception.code, "E3013")

        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import language\nlanguage.normalize("text", "BAD")')
        self.assertEqual(caught.exception.code, "E3014")

    def test_unknown_module(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Unknown standard module"):
            self.execute("import unknown")

    def test_import_rejects_quoted_file_path(self):
        with self.assertRaisesRegex(ParseError, "file paths and external modules are not allowed"):
            self.execute('import "../outside.thx"')

    def test_import_rejects_absolute_path(self):
        with self.assertRaisesRegex(ParseError, "file paths and external modules are not allowed"):
            self.execute('import "/tmp/outside.thx"')

    def test_import_rejects_url(self):
        with self.assertRaisesRegex(ParseError, "file paths and external modules are not allowed"):
            self.execute('import "https://example.com/module.thx"')

    def test_unknown_member(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "has no member"):
            self.execute("import math\nprint(math.not_real)")

    def test_invalid_json_has_language_error(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "invalid JSON"):
            self.execute('import json\njson.parse("{")')

    def test_math_round_requires_integer_digits(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "digits must be an integer"):
            self.execute("import math\nmath.round(2.5, 1.5)")

    def test_string_split_rejects_empty_separator(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "separator cannot be empty"):
            self.execute('import string\nstring.split("abc", "")')

    def test_string_replace_rejects_oversized_result(self):
        source = 'import string\nstring.replace("' + ("a" * 500001) + '", "a", "' + ("b" * 2) + '")'
        with self.assertRaisesRegex(RuntimeErrorThangix, "1000000 character limit"):
            self.execute(source)

    def test_string_split_rejects_oversized_array(self):
        source = 'import string\nstring.split("' + (",".join(["x"] * 100002)) + '", ",")'
        with self.assertRaisesRegex(RuntimeErrorThangix, "100000 item limit"):
            self.execute(source)

    def test_list_push_rejects_oversized_array(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "100000 item limit"):
            self.execute("import list\nlist.push(range(100000), 1)")

    def test_json_rejects_non_standard_constants(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "invalid JSON"):
            self.execute('import json\njson.parse("NaN")')

    def test_io_read_line_and_number(self):
        inputs = iter(["Thangix", "42"])
        output = self.execute(
            'import io\nprint(io.read_line("Name:"))\nprint(io.read_number("Age:"))',
            input_fn=lambda prompt: next(inputs),
        )
        self.assertEqual(output, ["Thangix", "42"])

    def test_io_read_number_rejects_non_finite_values(self):
        for value in ("nan", "inf", "-inf", "1e9999"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(RuntimeErrorThangix, "number must be finite"):
                    self.execute(
                        'import io\nio.read_number()',
                        input_fn=lambda prompt, value=value: value,
                    )

    def test_collections_unique_preserves_order_and_mixed_values(self):
        self.assertEqual(
            self.execute('import collections\nprint(collections.unique([1, "1", 2, 1, "1"]))'),
            ["[1, 1, 2]"],
        )

    def test_collections_unique_handles_unhashable_values(self):
        self.assertEqual(
            self.execute("import collections\nprint(collections.unique([[1], [1], [2]]))"),
            ["[[1], [2]]"],
        )

    def test_io_print(self):
        self.assertEqual(
            self.execute('import io\nio.print("hello", 42, true)'),
            ["hello 42 true"],
        )

    def test_file_read_write_append_and_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            output = self.execute(
                'import file\nfile.write_text("notes.txt", "A")\nfile.append_text("notes.txt", "B")\nprint(file.exists("notes.txt"))\nprint(file.read_text("notes.txt"))',
                file_root=directory,
            )
            self.assertEqual(output, ["true", "AB"])
            self.assertEqual(
                (Path(directory) / ".thangix_data" / "notes.txt").read_text(),
                "AB",
            )

    def test_file_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.write_text("../outside.txt", "no")', file_root=directory)

    def test_file_rejects_absolute_path(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "data directory"):
                self.execute('import file\nfile.exists("/tmp/outside.txt")', file_root=directory)

    def test_file_rejects_symlink_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / "outside.txt"
            outside.write_text("protected", encoding="utf-8")
            data = root / ".thangix_data"
            data.mkdir()
            link = data / "escape.txt"
            try:
                link.symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("symbolic links are unavailable on this platform")
            with self.assertRaisesRegex(RuntimeErrorThangix, "symbolic links"):
                self.execute('import file\nfile.read_text("escape.txt")', file_root=directory)

    def test_file_rejects_symlinked_data_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / "outside"
            outside.mkdir()
            try:
                (root / ".thangix_data").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symbolic links are unavailable on this platform")
            with self.assertRaisesRegex(RuntimeErrorThangix, "symbolic link"):
                self.execute('import file\nfile.exists("notes.txt")', file_root=directory)

    def test_file_read_enforces_size_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / ".thangix_data"
            data.mkdir()
            (data / "large.txt").write_bytes(b"x" * 1_000_001)
            with self.assertRaisesRegex(RuntimeErrorThangix, "exceeds 1 MB limit"):
                self.execute('import file\nfile.read_text("large.txt")', file_root=directory)

    def test_file_read_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeErrorThangix, "file does not exist"):
                self.execute('import file\nfile.read_text("missing.txt")', file_root=directory)


    def test_standard_library_errors_have_stable_codes_hints_and_locations(self):
        cases = (
            ('import math\nmath.sqrt(-1)', "E3004"),
            ('import string\nstring.upper(1)', "E3003"),
            ('import math\nmath.sqrt()', "E3002"),
            ('import math\nmath.unknown()', "E3001"),
            ('import math\nprint(math.unknown_member)', "E3001"),
            ('import json\njson.parse("{")', "E3006"),
            ('import random\nrandom.randint(5, 1)', "E3004"),
            ('import list\nlist.pop([])', "E3004"),
            ('import file\nfile.read_text("../outside.txt")', "E3007"),
            ('import file\nfile.read_text("missing.txt")', "E3008"),
        )
        for source, expected_code in cases:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    self.execute(source, file_root=directory)
                error = caught.exception
                self.assertEqual(error.code, expected_code)
                self.assertTrue(error.hint)
                self.assertEqual((error.line, error.column), (2, 1))


    def test_unknown_standard_library_apis_have_stable_codes(self):
        modules = ("math", "string", "list", "random", "json", "time", "collections", "io", "file", "language")
        for module in modules:
            with self.subTest(module=module), tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    self.execute(f"import {module}\n{module}.unknown_function()", file_root=directory)
                self.assertEqual(caught.exception.code, "E3001")
                self.assertTrue(caught.exception.hint)
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import system\nsystem.unknown_member")
        self.assertEqual(caught.exception.code, "E3001")

    def test_io_input_failure_has_stable_diagnostic(self):
        def unavailable(_prompt):
            raise EOFError
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import io\nio.read_line()', input_fn=unavailable)
        self.assertEqual(caught.exception.code, "E3005")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_io_output_failure_has_stable_diagnostic(self):
        def unavailable(_value):
            raise OSError
        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source('import io\nio.print("hello")', output=unavailable)
        self.assertEqual(caught.exception.code, "E3005")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_io_non_finite_number_has_stable_diagnostic(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import io\nio.read_number()', input_fn=lambda prompt: "nan")
        self.assertEqual(caught.exception.code, "E3004")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_stdlib_collection_growth_limit_has_stable_code(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import list\nlist.push(range(100000), 1)")
        self.assertEqual(caught.exception.code, "E3009")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_file_size_limit_has_dedicated_code(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / ".thangix_data"
            data.mkdir()
            (data / "large.txt").write_bytes(b"x" * 1_000_001)
            with self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute('import file\nfile.read_text("large.txt")', file_root=directory)
        self.assertEqual(caught.exception.code, "E3009")
        self.assertTrue(caught.exception.hint)

    def test_wrong_module_argument_type(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "requires a string"):
            self.execute("import string\nstring.upper(42)")


    def test_list_sort_rejects_mixed_numeric_types_like_language_ordering(self):
        for source in (
            "import list\nlist.sort([1, 2.0])",
            "import list\nlist.sort([true, false])",
        ):
            with self.subTest(source=source):
                with self.assertRaises(RuntimeErrorThangix) as caught:
                    self.execute(source)
                self.assertEqual(caught.exception.code, "E3004")

    def test_list_sort_accepts_homogeneous_orderable_types(self):
        cases = (
            ("import list\nprint(list.sort([3, 1, 2]))", "[1, 2, 3]"),
            ("import list\nprint(list.sort([3.0, 1.0, 2.0]))", "[1.0, 2.0, 3.0]"),
            ('import list\nprint(list.sort(["c", "a", "b"]))', '["a", "b", "c"]'),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(self.execute(source), [expected])

if __name__ == "__main__":
    unittest.main()
