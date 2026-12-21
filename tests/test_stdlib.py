import tempfile
import unittest
from pathlib import Path

from thangix.cli import run_source
from thangix.parser import ParseError
from thangix.runtime import RuntimeErrorThangix


class StandardLibraryTests(unittest.TestCase):
    def execute(self, source, input_fn=input, file_root=None):
        output = []
        run_source(source, output.append, input_fn=input_fn, file_root=file_root)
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


    def test_crypto_token_is_url_safe_and_uses_requested_entropy(self):
        output = self.execute(
            'import crypto\nlet token = crypto.token(32)\nprint(len(token))\nprint(crypto.verify_hmac("x", "y", token))'
        )
        self.assertEqual(output, ["43", "false"])

    def test_crypto_tokens_are_distinct(self):
        output = self.execute(
            'import crypto\nprint(crypto.token(32) != crypto.token(32))'
        )
        self.assertEqual(output, ["true"])

    def test_crypto_token_rejects_weak_or_invalid_lengths(self):
        for source in (
            "import crypto\ncrypto.token(15)",
            "import crypto\ncrypto.token(65)",
            "import crypto\ncrypto.token(2.5)",
        ):
            with self.subTest(source=source):
                with self.assertRaises(RuntimeErrorThangix):
                    self.execute(source)

    def test_crypto_base64_round_trip(self):
        self.assertEqual(
            self.execute(
                'import crypto\nlet encoded = crypto.base64_encode("Thangix xin chào")\nprint(encoded)\nprint(crypto.base64_decode(encoded))'
            ),
            ["VGhhbmdpeCB4aW4gY2jDoG8=", "Thangix xin chào"],
        )

    def test_crypto_base64_rejects_invalid_input(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "invalid Base64"):
            self.execute('import crypto\ncrypto.base64_decode("not base64!")')

    def test_crypto_base64_rejects_non_utf8_content(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "valid UTF-8"):
            self.execute('import crypto\ncrypto.base64_decode("/w==")')

    def test_crypto_hex_round_trip(self):
        self.assertEqual(
            self.execute(
                'import crypto\nlet encoded = crypto.hex_encode("Thangix")\nprint(encoded)\nprint(crypto.hex_decode(encoded))'
            ),
            ["5468616e676978", "Thangix"],
        )

    def test_crypto_hex_rejects_invalid_utf8(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "valid UTF-8"):
            self.execute('import crypto\ncrypto.hex_decode("ff")')

    def test_crypto_sha256_matches_standard_vector(self):
        self.assertEqual(
            self.execute('import crypto\nprint(crypto.sha256("abc"))'),
            ["ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"],
        )

    def test_crypto_hmac_sha256_and_verification(self):
        self.assertEqual(
            self.execute(
                'import crypto\nlet signature = crypto.hmac_sha256("message", "secret")\nprint(signature)\nprint(crypto.verify_hmac("message", "secret", signature))\nprint(crypto.verify_hmac("changed", "secret", signature))'
            ),
            [
                "8b5f48702995c1598c573db1e21866a9b825d4a794d169d7060a03605796360b",
                "true",
                "false",
            ],
        )

    def test_crypto_hmac_rejects_empty_key(self):
        for source in (
            'import crypto\ncrypto.hmac_sha256("message", "")',
            'import crypto\ncrypto.verify_hmac("message", "", "00")',
        ):
            with self.subTest(source=source):
                with self.assertRaisesRegex(RuntimeErrorThangix, "key cannot be empty"):
                    self.execute(source)

    def test_crypto_verification_rejects_malformed_signature(self):
        self.assertEqual(
            self.execute('import crypto\nprint(crypto.verify_hmac("message", "secret", "invalid"))'),
            ["false"],
        )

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
        modules = ("math", "string", "list", "random", "json", "time", "collections", "io", "file")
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


if __name__ == "__main__":
    unittest.main()
