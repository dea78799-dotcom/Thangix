import unittest

from thangix.cli import run_source
from thangix.parser import ParseError
from thangix.runtime import RuntimeErrorThangix


class SwitchCaseTests(unittest.TestCase):
    def execute(self, source):
        output = []
        run_source(source, output.append)
        return output

    def test_matching_case_runs_only_its_block(self):
        self.assertEqual(
            self.execute(
                'let value = 2\n'
                'switch value {\n'
                '    case 1 { print("one") }\n'
                '    case 2 { print("two") }\n'
                '    case 3 { print("three") }\n'
                '}'
            ),
            ["two"],
        )

    def test_default_runs_when_no_case_matches(self):
        self.assertEqual(
            self.execute(
                'switch "other" {\n'
                '    case "known" { print("known") }\n'
                '    default { print("fallback") }\n'
                '}'
            ),
            ["fallback"],
        )

    def test_switch_without_default_can_match_nothing(self):
        self.assertEqual(
            self.execute('switch 9 { case 1 { print("one") } }'),
            [],
        )

    def test_selector_is_evaluated_once(self):
        self.assertEqual(
            self.execute(
                'let calls = 0\n'
                'fn get_value() { calls = calls + 1 return 2 }\n'
                'switch get_value() {\n'
                '    case 1 { print("one") }\n'
                '    case 2 { print(calls) }\n'
                '}'
            ),
            ["1"],
        )

    def test_boolean_does_not_match_integer_case(self):
        self.assertEqual(
            self.execute(
                'switch true {\n'
                '    case 1 { print("integer") }\n'
                '    case true { print("boolean") }\n'
                '}'
            ),
            ["boolean"],
        )

    def test_numeric_integer_and_float_cases_match(self):
        self.assertEqual(
            self.execute(
                'switch 2 {\n'
                '    case 2.0 { print("number") }\n'
                '}'
            ),
            ["number"],
        )

    def test_first_matching_case_wins(self):
        self.assertEqual(
            self.execute(
                'switch 1 {\n'
                '    case 1 { print("first") }\n'
                '    case 1 { print("second") }\n'
                '}'
            ),
            ["first"],
        )

    def test_default_must_be_last(self):
        with self.assertRaises(ParseError):
            self.execute(
                'switch 1 {\n'
                '    default { print("fallback") }\n'
                '    case 1 { print("one") }\n'
                '}'
            )

    def test_duplicate_default_is_rejected(self):
        with self.assertRaises(ParseError):
            self.execute(
                'switch 1 {\n'
                '    default { print("first") }\n'
                '    default { print("second") }\n'
                '}'
            )

    def test_switch_rejects_non_scalar_selector(self):
        with self.assertRaises(RuntimeErrorThangix):
            self.execute('switch [1, 2] { case 1 { print("one") } }')


if __name__ == "__main__":
    unittest.main()
