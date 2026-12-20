import unittest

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

    def test_builtin_signature_names_match_runtime_dispatch(self):
        self.assertEqual(set(BUILTINS), set(BUILTIN_FUNCTION_NAMES))

    def test_builtin_print_runtime_enforces_signature_maximum(self):
        source = "print(" + ",".join("1" for _ in range(10001)) + ")"
        from thangix.cli import run_source
        from thangix.runtime import RuntimeErrorThangix

        with self.assertRaises(RuntimeErrorThangix) as caught:
            run_source(source, output=lambda _value: None)
        self.assertEqual(caught.exception.code, "E2005")


if __name__ == "__main__":
    unittest.main()
