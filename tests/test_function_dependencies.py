import unittest

from thangix.function_dependencies import function_dependency_plan
from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.type_checker import TypeChecker
from thangix.types import STRING


class FunctionDependencyLexicalScopeTests(unittest.TestCase):
    def analyze(self, source):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        return checker

    def plan(self, source):
        program = Parser(Lexer(source).tokenize()).parse()
        functions = [
            (statement.statement.name, statement.statement)
            for statement in program.statements
            if hasattr(statement, "statement")
            and statement.statement.__class__.__name__ == "Function"
        ]
        return function_dependency_plan(functions, set())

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

    def test_nested_function_declaration_shadows_outer_function_from_block_start(self):
        order, recursive = self.plan(
            "fn caller() {\n"
            "    return helper()\n"
            "    fn helper() { return 1 }\n"
            "}\n"
            "fn helper() { return \"outer\" }\n"
        )

        self.assertEqual(order, [0, 1])
        self.assertEqual(recursive, set())

    def test_nested_struct_declaration_shadows_outer_function_from_block_start(self):
        order, recursive = self.plan(
            "fn caller() {\n"
            "    return helper()\n"
            "    struct helper {}\n"
            "}\n"
            "fn helper() { return \"outer\" }\n"
        )

        self.assertEqual(order, [0, 1])
        self.assertEqual(recursive, set())

    def test_nested_import_shadows_outer_function_from_block_start(self):
        order, recursive = self.plan(
            "fn caller() {\n"
            "    return helper()\n"
            "    import helper\n"
            "}\n"
            "fn helper() { return \"outer\" }\n"
        )

        self.assertEqual(order, [0, 1])
        self.assertEqual(recursive, set())


    def test_same_block_let_shadows_outer_function_from_block_start(self):
        order, recursive = self.plan(
            "fn caller() {\n"
            "    return helper()\n"
            "    let helper = 1\n"
            "}\n"
            "fn helper() { return \"outer\" }\n"
        )

        self.assertEqual(order, [0, 1])
        self.assertEqual(recursive, set())

    def test_let_initializer_can_depend_on_outer_function_before_shadowing(self):
        order, recursive = self.plan(
            "fn caller() {\n"
            "    let helper = helper()\n"
            "    return helper\n"
            "}\n"
            "fn helper() { return 1 }\n"
        )

        self.assertEqual(order, [1, 0])
        self.assertEqual(recursive, set())

    def test_for_loop_variable_shadows_outer_function(self):
        order, recursive = self.plan(
            "fn caller(items) {\n"
            "    for helper in items { return helper() }\n"
            "}\n"
            "fn helper() { return \"outer\" }\n"
        )

        self.assertEqual(order, [0, 1])
        self.assertEqual(recursive, set())

    def test_catch_variable_shadows_outer_function(self):
        order, recursive = self.plan(
            "fn caller() {\n"
            "    try { throw 1 } catch (helper) { return helper() }\n"
            "}\n"
            "fn helper() { return \"outer\" }\n"
        )

        self.assertEqual(order, [0, 1])
        self.assertEqual(recursive, set())


    def test_assignment_in_one_branch_does_not_hide_sibling_function_dependency(self):
        order, recursive = self.plan(
            "fn caller(flag) {\n"
            "    if flag { helper = 1 } else { return helper() }\n"
            "}\n"
            "fn helper() { return \"ready\" }\n"
        )

        self.assertEqual(order, [1, 0])
        self.assertEqual(recursive, set())


    def test_assignment_in_unconditional_nested_block_reaches_following_statements(self):
        order, recursive = self.plan(
            "fn caller() {\n"
            "    { helper = 1 }\n"
            "    return helper()\n"
            "}\n"
            "fn helper() { return \"ready\" }\n"
        )

        self.assertEqual(order, [0, 1])
        self.assertEqual(recursive, set())

    def test_assignment_in_both_branches_reaches_following_statements(self):
        order, recursive = self.plan(
            "fn caller(flag) {\n"
            "    if flag { helper = 1 } else { helper = 2 }\n"
            "    return helper()\n"
            "}\n"
            "fn helper() { return \"ready\" }\n"
        )

        self.assertEqual(order, [0, 1])
        self.assertEqual(recursive, set())

if __name__ == "__main__":
    unittest.main()
