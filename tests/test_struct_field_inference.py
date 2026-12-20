import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.type_checker import TypeAnalysisError, TypeChecker
from thangix.types import INT, NULL, STRING, UNKNOWN, union_of


class StructFieldTypeInferenceTests(unittest.TestCase):
    def analyze(self, source):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        return checker

    def test_unwritten_struct_field_is_null(self):
        checker = self.analyze(
            "struct Counter { let value fn read() { return self.value } }\n"
            "let counter = Counter()\n"
            "let result = counter.read()"
        )
        self.assertIs(checker.scope.get("result"), NULL)

    def test_method_field_write_includes_initial_null(self):
        checker = self.analyze(
            "struct Counter { let value "
            "fn set() { self.value = 7 } "
            "fn read() { return self.value } }\n"
            "let counter = Counter()\n"
            "let result = counter.read()"
        )
        self.assertEqual(checker.scope.get("result"), union_of(NULL, INT))

    def test_top_level_field_write_is_visible_to_method_inference(self):
        checker = self.analyze(
            "struct Counter { let value fn read() { return self.value } }\n"
            "let counter = Counter()\n"
            "counter.value = 9\n"
            "let result = counter.read()"
        )
        self.assertEqual(checker.scope.get("result"), union_of(NULL, INT))

    def test_nested_branch_field_writes_are_unioned(self):
        checker = self.analyze(
            "struct Counter { let value "
            "fn set(flag) { "
            "if flag { self.value = 1 } else { self.value = 2 } "
            "} "
            "fn read() { return self.value } }\n"
            "let counter = Counter()\n"
            "let result = counter.read()"
        )
        self.assertEqual(checker.scope.get("result"), union_of(NULL, INT))

    def test_branch_field_writes_with_different_types_are_unioned(self):
        checker = self.analyze(
            'struct Counter { let value '
            'fn set(flag) { '
            'if flag { self.value = 1 } else { self.value = "text" } '
            '} '
            'fn read() { return self.value } }\\n'
            'let counter = Counter()\\n'
            'let result = counter.read()'
        )
        self.assertEqual(
            checker.scope.get("result"),
            union_of(NULL, INT, STRING),
        )

    def test_branch_field_write_without_else_keeps_initial_null(self):
        checker = self.analyze(
            'struct Counter { let value '
            'fn set(flag) { if flag { self.value = 1 } } '
            'fn read() { return self.value } }\\n'
            'let counter = Counter()\\n'
            'let result = counter.read()'
        )
        self.assertEqual(checker.scope.get("result"), union_of(NULL, INT))

    def test_parameter_based_field_write_remains_unknown(self):
        checker = self.analyze(
            "struct Counter { let value "
            "fn set(value) { self.value = value } "
            "fn read() { return self.value } }\n"
            "let counter = Counter()\n"
            "let result = counter.read()"
        )
        self.assertIs(checker.scope.get("result"), UNKNOWN)

    def test_dynamic_receiver_write_invalidates_matching_field(self):
        checker = self.analyze(
            "struct Counter { let value fn read() { return self.value } }\n"
            "fn update(target) { target.value = 5 }\n"
            "let counter = Counter()\n"
            "let result = counter.read()"
        )
        self.assertIs(checker.scope.get("result"), UNKNOWN)

    def test_dynamic_method_call_invalidates_struct_field_types(self):
        checker = self.analyze(
            "struct Counter { let value fn read() { return self.value } }\n"
            "fn invoke(target) { target.run() }\n"
            "let counter = Counter()\n"
            "let result = counter.read()"
        )
        self.assertIs(checker.scope.get("result"), UNKNOWN)

    def test_invalid_field_write_expression_still_reports_type_error(self):
        with self.assertRaises(TypeAnalysisError):
            self.analyze(
                'struct Counter { let value fn set() { self.value = "bad" + 1 } }'
            )


if __name__ == "__main__":
    unittest.main()
