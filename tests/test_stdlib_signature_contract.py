import tempfile
import unittest
from pathlib import Path

from thangix.runtime import BUILTIN_FUNCTION_NAMES
from thangix.stdlib import MODULES as RUNTIME_MODULES, StandardLibraryError, StandardModule
from thangix.type_signatures import BUILTINS, MODULES as MODULE_SIGNATURES, Signature


RUNTIME_FUNCTIONS = {
    "math": {"sqrt", "floor", "ceil", "abs", "round", "min", "max", "pow"},
    "string": {"upper", "lower", "trim", "split", "contains", "starts_with", "ends_with", "replace", "join"},
    "list": {"len", "push", "pop", "sort", "reverse", "contains", "index_of", "copy"},
    "random": {"randint", "choice"},
    "json": {"stringify", "parse"},
    "time": {"unix", "unix_ms", "iso"},
    "collections": {"unique", "count"},
    "language": {"detect", "translate", "country", "locale", "timezone", "normalize", "languages"},
    "io": {"print", "read_line", "read_number"},
    "file": {"exists", "read_text", "write_text", "append_text"},
    "system": set(),
}

RUNTIME_CONSTANTS = {
    "math": {"pi", "e"},
    "string": set(),
    "list": set(),
    "random": set(),
    "json": set(),
    "time": set(),
    "collections": set(),
    "language": set(),
    "io": set(),
    "file": set(),
    "system": {"name", "version", "implementation"},
}


class StandardLibrarySignatureContractTests(unittest.TestCase):
    def test_runtime_and_type_checker_expose_the_same_modules(self):
        self.assertEqual(set(RUNTIME_MODULES), set(MODULE_SIGNATURES))
        self.assertEqual(set(RUNTIME_MODULES), set(RUNTIME_FUNCTIONS))

    def test_runtime_and_type_checker_expose_the_same_members(self):
        for module_name, (_, constants) in RUNTIME_MODULES.items():
            with self.subTest(module=module_name):
                signatures = MODULE_SIGNATURES[module_name]
                runtime_functions = RUNTIME_FUNCTIONS[module_name]
                runtime_constants = RUNTIME_CONSTANTS[module_name]
                signature_functions = {
                    name for name, value in signatures.items()
                    if isinstance(value, Signature)
                }
                signature_constants = set(signatures) - signature_functions

                self.assertEqual(runtime_functions, signature_functions)
                self.assertEqual(runtime_constants, signature_constants)
                self.assertEqual(runtime_constants, set(constants))

    def test_runtime_arity_matches_every_module_signature(self):
        for module_name, members in MODULE_SIGNATURES.items():
            module = StandardModule(
                module_name,
                input_fn=lambda _prompt: "1",
                output=lambda _value: None,
                stringify=str,
            )
            for member_name, signature in members.items():
                if not isinstance(signature, Signature):
                    continue
                with self.subTest(module=module_name, member=member_name):
                    if signature.minimum:
                        with self.assertRaises(StandardLibraryError) as caught:
                            module.call(member_name, [None] * (signature.minimum - 1))
                        self.assertEqual(caught.exception.code, "E3002")

                    try:
                        module.call(member_name, [None] * signature.minimum)
                    except StandardLibraryError as error:
                        self.assertNotEqual(error.code, "E3002")

                    with self.assertRaises(StandardLibraryError) as caught:
                        module.call(member_name, [None] * (signature.maximum + 1))
                    self.assertEqual(caught.exception.code, "E3002")

    @staticmethod
    def _matches_type(value, value_type):
        if value_type.kind in ("Any", "Unknown"):
            return True
        if value_type.kind == "Union":
            return any(
                StandardLibrarySignatureContractTests._matches_type(value, member)
                for member in value_type.arguments
            )
        if value_type.kind == "Null":
            return value is None
        if value_type.kind == "Bool":
            return type(value) is bool
        if value_type.kind == "Int":
            return type(value) is int
        if value_type.kind == "Float":
            return type(value) is float
        if value_type.kind == "String":
            return type(value) is str
        if value_type.kind == "Array":
            return isinstance(value, list) and all(
                StandardLibrarySignatureContractTests._matches_type(item, value_type.arguments[0])
                for item in value
            )
        if value_type.kind == "Dict":
            return isinstance(value, dict) and all(
                StandardLibrarySignatureContractTests._matches_type(key, value_type.arguments[0])
                and StandardLibrarySignatureContractTests._matches_type(item, value_type.arguments[1])
                for key, item in value.items()
            )
        return False

    def test_runtime_return_values_match_standard_library_signatures(self):
        samples = {
            "math": {
                "sqrt": [4], "floor": [4.2], "ceil": [4.2], "abs": [-2],
                "round": [2.5, 1], "min": [1, 2], "max": [1, 2], "pow": [2, 3],
            },
            "string": {
                "upper": ["a"], "lower": ["A"], "trim": [" a "],
                "split": ["a,b", ","], "contains": ["abc", "b"],
                "starts_with": ["abc", "a"], "ends_with": ["abc", "c"],
                "replace": ["aba", "a", "b"], "join": ["-", ["a", "b"]],
            },
            "list": {
                "len": [[1]], "push": [[1], 2], "pop": [[1]], "sort": [[2, 1]],
                "reverse": [[1, 2]], "contains": [[1], 1], "index_of": [[1], 1],
                "copy": [[1]],
            },
            "random": {"randint": [1, 1], "choice": [[1]]},
            "json": {"stringify": [[1]], "parse": ["[1]"]},
            "time": {"unix": [], "unix_ms": [], "iso": []},
            "collections": {"unique": [[1, 1]], "count": [[1, 1], 1]},
            "language": {
                "detect": ["hello world"],
                "translate": ["hello", "vi"],
                "country": [], "locale": [], "timezone": [],
                "normalize": ["text"], "languages": [],
            },
            "io": {"print": ["sample"], "read_line": [], "read_number": []},
            "file": {
                "exists": ["seed.txt"], "read_text": ["seed.txt"],
                "write_text": ["written.txt", "ok"],
                "append_text": ["seed.txt", "more"],
            },
        }

        with tempfile.TemporaryDirectory() as directory:
            data_directory = Path(directory) / ".thangix_data"
            data_directory.mkdir()
            (data_directory / "seed.txt").write_text("seed", encoding="utf-8")

            for module_name, calls in samples.items():
                module = StandardModule(
                    module_name,
                    input_fn=lambda _prompt: "2.5",
                    output=lambda _value: None,
                    stringify=str,
                    file_root=directory,
                    language_provider=lambda _text, _source, _target: "translated",
                )
                for member_name, arguments in calls.items():
                    with self.subTest(module=module_name, member=member_name):
                        result = module.call(member_name, arguments)
                        expected = MODULE_SIGNATURES[module_name][member_name].returns
                        self.assertTrue(
                            self._matches_type(result, expected),
                            f"{module_name}.{member_name} returned {type(result).__name__}, expected {expected}",
                        )

            for module_name, (_, constants) in RUNTIME_MODULES.items():
                for constant_name, value in constants.items():
                    with self.subTest(module=module_name, constant=constant_name):
                        expected = MODULE_SIGNATURES[module_name][constant_name]
                        self.assertTrue(self._matches_type(value, expected))

    def test_language_dictionary_signatures_require_string_keys(self):
        from thangix.types import STRING

        for member_name in ("detect", "translate", "country", "locale", "timezone"):
            with self.subTest(member=member_name):
                value_type = MODULE_SIGNATURES["language"][member_name].returns
                self.assertEqual(value_type.kind, "Dict")
                self.assertEqual(value_type.arguments[0], STRING)
                self.assertEqual(value_type.arguments[1].kind, "Any")

    def test_builtin_signature_names_match_runtime_dispatch(self):
        self.assertEqual(set(BUILTINS), set(BUILTIN_FUNCTION_NAMES))

    def test_builtin_print_runtime_accepts_signature_maximum(self):
        from thangix.cli import run_source

        output = []
        source = "print(" + ",".join("1" for _ in range(10000)) + ")"
        run_source(source, output=output.append)
        self.assertEqual(len(output), 1)
        self.assertEqual(output[0].count(" "), 9999)

    def test_builtin_print_runtime_enforces_signature_maximum(self):
        source = "print(" + ",".join("1" for _ in range(10001)) + ")"
        from thangix.cli import run_source
        from thangix.runtime import RuntimeErrorThangix

        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source, output=lambda _value: None)
        self.assertEqual(caught.exception.code, "E2005")

    def test_io_print_runtime_accepts_signature_maximum(self):
        output = []
        module = StandardModule(
            "io",
            input_fn=lambda _prompt: "",
            output=output.append,
            stringify=str,
        )
        self.assertIsNone(module.call("print", [1] * 10000))
        self.assertEqual(len(output), 1)
        self.assertEqual(output[0].count(" "), 9999)


if __name__ == "__main__":
    unittest.main()
