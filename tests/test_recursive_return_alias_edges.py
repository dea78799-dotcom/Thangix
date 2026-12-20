import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.type_checker import TypeChecker
from thangix.types import ANY, INT, STRING, UNKNOWN, array_of, union_of


def analyze(source):
    checker = TypeChecker()
    checker.analyze(Parser(Lexer(source).tokenize()).parse())
    return checker


class RecursiveReturnAliasEdgeCaseTests(unittest.TestCase):
    def test_mutually_recursive_functions_preserve_shared_captured_collection(self):
        source = (
            "let values = [1]\n"
            "let sibling = values\n"
            "fn first(flag) { if flag { return values } else { return second(true) } }\n"
            "fn second(flag) { if flag { return values } else { return first(true) } }\n"
            "let alias = first(false)\n"
            'push(alias, "text")'
        )
        checker = analyze(source)
        expected = array_of(union_of(INT, STRING))
        self.assertEqual(checker.scope.get("values"), expected)
        self.assertEqual(checker.scope.get("sibling"), expected)

    def test_mutually_recursive_functions_with_distinct_base_collections_are_ambiguous(self):
        source = (
            "let first_values = [1]\n"
            "let second_values = [2]\n"
            "fn first(flag) { if flag { return first_values } else { return second(true) } }\n"
            "fn second(flag) { if flag { return second_values } else { return first(true) } }\n"
            "let alias = first(false)\n"
            'push(alias, "text")'
        )
        checker = analyze(source)
        diagnostic = repr(checker.scope.function_return_aliases)
        self.assertIs(checker.scope.get("first_values"), ANY, diagnostic)
        self.assertIs(checker.scope.get("second_values"), ANY, diagnostic)


    def test_mutually_recursive_functions_preserve_parameter_alias(self):
        source = (
            "let values = [1]\n"
            "let sibling = values\n"
            "fn first(items, flag) { if flag { return items } else { return second(items, false) } }\n"
            "fn second(items, flag) { if flag { return items } else { return first(items, true) } }\n"
            "let alias = first(values, false)\n"
            'push(alias, "text")'
        )
        checker = analyze(source)
        expected = array_of(union_of(INT, STRING))
        self.assertEqual(checker.scope.get("values"), expected)
        self.assertEqual(checker.scope.get("sibling"), expected)

    def test_three_function_recursive_cycle_preserves_parameter_alias(self):
        source = (
            "let values = [1]\n"
            "let sibling = values\n"
            "fn first(items, flag) { if flag { return items } else { return second(items, false) } }\n"
            "fn second(items, flag) { if flag { return items } else { return third(items, false) } }\n"
            "fn third(items, flag) { if flag { return items } else { return first(items, true) } }\n"
            "let alias = first(values, false)\n"
            'push(alias, "text")'
        )
        checker = analyze(source)
        expected = array_of(union_of(INT, STRING))
        self.assertEqual(checker.scope.get("values"), expected)
        self.assertEqual(checker.scope.get("sibling"), expected)

    def test_recursive_function_without_concrete_base_return_stays_unknown(self):
        source = (
            "fn loop_forever(flag) { if flag { return loop_forever(false) } else { return loop_forever(true) } }"
        )
        checker = analyze(source)
        self.assertEqual(checker.scope.get("loop_forever").return_type, UNKNOWN)
        self.assertNotIn("loop_forever", checker.scope.function_return_aliases)


    def test_recursive_parameter_alias_survives_argument_permutation(self):
        source = (
            "let values = [1]\\n"
            "let sibling = values\\n"
            "let unrelated = [2]\\n"
            "fn first(items, other, flag) { if flag { return items } else { return second(other, items, false) } }\\n"
            "fn second(items, other, flag) { if flag { return other } else { return first(other, items, true) } }\\n"
            "let alias = first(values, unrelated, false)\\n"
            'push(alias, "text")'
        )
        checker = analyze(source)
        expected = array_of(union_of(INT, STRING))
        self.assertEqual(checker.scope.get("values"), expected)
        self.assertEqual(checker.scope.get("sibling"), expected)
        self.assertEqual(checker.scope.get("unrelated"), array_of(INT))


if __name__ == "__main__":
    unittest.main()