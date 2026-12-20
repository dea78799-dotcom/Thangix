import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.type_checker import TypeAnalysisError, analyze_types


def check(source):
    return analyze_types(Parser(Lexer(source).tokenize()).parse())


class TypeSignatureEdgeCaseTests(unittest.TestCase):
    def assert_diagnostic(self, source, code):
        with self.assertRaises(TypeAnalysisError) as caught:
            check(source)
        self.assertEqual(caught.exception.code, code)

    def test_optional_standard_library_arguments_accept_both_valid_arities(self):
        check('import math\nmath.round(2.5)')
        check('import math\nmath.round(2.5, 1)')
        check('import string\nstring.split("a,b")')
        check('import string\nstring.split("a,b", ",")')

    def test_optional_standard_library_arguments_reject_wrong_arity(self):
        self.assert_diagnostic('import math\nmath.round(2.5, 1, 0)', "E5103")
        self.assert_diagnostic('import string\nstring.split("a,b", ",", "x")', "E5103")

    def test_variadic_builtin_checks_minimum_maximum_and_element_types(self):
        check('range(3)')
        check('range(1, 3)')
        check('range(1, 3, 1)')
        self.assert_diagnostic('range()', "E5103")
        self.assert_diagnostic('range(1, 2, 3, 4)', "E5103")
        self.assert_diagnostic('range(1, "2")', "E5104")

    def test_variadic_standard_library_checks_minimum_maximum_and_element_types(self):
        check('import math\nmath.min(1)')
        check('import math\nmath.min(1, 2, 3)')
        self.assert_diagnostic('import math\nmath.min()', "E5103")
        self.assert_diagnostic(
            'import math\nmath.min(' + ','.join(['1'] * 10001) + ')',
            "E5103",
        )
        self.assert_diagnostic('import math\nmath.min(1, "2")', "E5104")

    def test_union_argument_requires_every_member_to_match_parameter_type(self):
        check('import math\nlet value = [1, 2.5][0]\nmath.sqrt(value)')
        self.assert_diagnostic(
            'import math\nlet value = [1, "text"][0]\nmath.sqrt(value)',
            "E5104",
        )

    def test_user_functions_require_exact_argument_count(self):
        check('fn add(left, right) { return left + right }\nadd(1, 2)')
        self.assert_diagnostic(
            'fn add(left, right) { return left + right }\nadd(1)',
            "E5103",
        )
        self.assert_diagnostic(
            'fn add(left, right) { return left + right }\nadd(1, 2, 3)',
            "E5103",
        )


if __name__ == "__main__":
    unittest.main()
