import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.type_checker import TypeChecker
from thangix.types import STRING


class FunctionDependencyLexicalScopeTests(unittest.TestCase):
    def analyze(self, source):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        return checker

    def test_branch_local_binding_does_not_shadow_outer_function_after_branch(self):
        checker = self.analyze(
            "fn caller(flag) {\n"
            "    if flag { let helper = 1 }\n"
            "    return helper()\n"
            "}\n"
            "fn helper() { return \"ready\" }\n"
            "let result = caller(true)\n"
        )

        self.assertIs(checker.scope.get("helper").return_type, STRING)
        self.assertIs(checker.scope.get("caller").return_type, STRING)
        self.assertIs(checker.scope.get("result"), STRING)

    def test_branch_local_binding_does_not_shadow_function_in_sibling_branch(self):
        checker = self.analyze(
            "fn caller(flag) {\n"
            "    if flag { let helper = 1 } else { return helper() }\n"
            "    return helper()\n"
            "}\n"
            "fn helper() { return \"ready\" }\n"
        )

        self.assertIs(checker.scope.get("helper").return_type, STRING)
        self.assertIs(checker.scope.get("caller").return_type, STRING)


    def test_branch_local_assignment_does_not_shadow_outer_function_after_branch(self):
        checker = self.analyze(
            "fn caller(flag) {\n"
            "    if flag {\n"
            "        let helper = 1\n"
            "        helper = 2\n"
            "    }\n"
            "    return helper()\n"
            "}\n"
            "fn helper() { return \"ready\" }\n"
        )

        self.assertIs(checker.scope.get("helper").return_type, STRING)
        self.assertIs(checker.scope.get("caller").return_type, STRING)

    def test_branch_local_assignment_does_not_shadow_function_in_sibling_branch(self):
        checker = self.analyze(
            "fn caller(flag) {\n"
            "    if flag { let helper = 1; helper = 2 } else { return helper() }\n"
            "    return helper()\n"
            "}\n"
            "fn helper() { return \"ready\" }\n"
        )

        self.assertIs(checker.scope.get("helper").return_type, STRING)
        self.assertIs(checker.scope.get("caller").return_type, STRING)



if __name__ == "__main__":
    unittest.main()
