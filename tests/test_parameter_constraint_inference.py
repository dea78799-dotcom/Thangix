import unittest

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.type_checker import TypeAnalysisError, TypeChecker
from thangix.types import INT, FLOAT, STRING, UNKNOWN, array_of, union_of


class ParameterConstraintInferenceTests(unittest.TestCase):
    def analyze(self, source):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        return checker

    def test_numeric_arithmetic_infers_numeric_parameter(self):
        checker = self.analyze("fn increment(value) { return value + 1 }")
        self.assertEqual(
            checker.scope.get("increment").parameters,
            (union_of(INT, FLOAT),),
        )

    def test_unary_minus_infers_numeric_parameter(self):
        checker = self.analyze("fn negate(value) { return -value }")
        self.assertEqual(
            checker.scope.get("negate").parameters,
            (union_of(INT, FLOAT),),
        )

    def test_builtin_signature_infers_string_parameter(self):
        checker = self.analyze("fn normalize(value) { return upper(value) }")
        self.assertEqual(checker.scope.get("normalize").parameters, (STRING,))

    def test_known_callee_constraint_propagates_to_caller(self):
        checker = self.analyze(
            "fn normalize(value) { return upper(value) }\n"
            "fn forward(value) { return normalize(value) }"
        )
        self.assertEqual(checker.scope.get("normalize").parameters, (STRING,))
        self.assertEqual(checker.scope.get("forward").parameters, (STRING,))

    def test_inferred_parameter_rejects_incompatible_call_argument(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze(
                "fn increment(value) { return value + 1 }\n"
                'increment("wrong")'
            )
        self.assertEqual(caught.exception.code, "E5104")

    def test_inferred_parameter_diagnostic_reports_nested_call_location(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze(
                "fn normalize(value) { return upper(value) }\n"
                "if true {\n"
                "  normalize(42)\n"
                "}"
            )
        self.assertEqual(caught.exception.code, "E5104")
        self.assertEqual((caught.exception.line, caught.exception.column), (3, 3))

    def test_broad_collection_constraint_narrows_to_specific_array_type(self):
        checker = self.analyze(
            'import string\n'
            'fn process(values) { len(values)\n return string.join("", values) }'
        )
        self.assertEqual(
            checker.scope.get("process").parameters,
            (array_of(STRING),),
        )

    def test_broad_collection_constraint_rejects_incompatible_array_argument(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze(
                'import string\n'
                'fn process(values) { len(values)\n return string.join("", values) }\n'
                'process([1])'
            )
        self.assertEqual(caught.exception.code, "E5104")

    def test_unknown_function_call_disables_parameter_collection_inference(self):
        checker = self.analyze(
            'import string\n'
            'fn process(values) { mystery(values)\n return string.join("", values) }'
        )
        self.assertIs(checker.scope.get("process").parameters[0], UNKNOWN)

    def test_unknown_method_call_disables_parameter_collection_inference(self):
        checker = self.analyze(
            'import string\n'
            'fn process(values, worker) { worker.mutate(values)\n'
            'return string.join("", values) }'
        )
        self.assertIs(checker.scope.get("process").parameters[0], UNKNOWN)

    def test_specific_collection_constraint_is_order_independent(self):
        checker = self.analyze(
            'import string\n'
            'fn process(values) { string.join("", values)\n len(values) }'
        )
        self.assertEqual(
            checker.scope.get("process").parameters,
            (array_of(STRING),),
        )

    def test_conflicting_constraints_remain_unknown(self):
        checker = self.analyze(
            "fn ambiguous(value) { "
            "let number = value + 1\n"
            "let text = upper(value)\n"
            "return value"
            "}"
        )
        self.assertIs(checker.scope.get("ambiguous").parameters[0], UNKNOWN)

    def test_unconstrained_identity_parameter_remains_unknown(self):
        checker = self.analyze("fn identity(value) { return value }")
        self.assertIs(checker.scope.get("identity").parameters[0], UNKNOWN)

    def test_two_unknown_operands_do_not_invent_parameter_types(self):
        checker = self.analyze(
            "fn combine(left, right) { return left + right }"
        )
        self.assertEqual(
            checker.scope.get("combine").parameters,
            (UNKNOWN, UNKNOWN),
        )

    def test_parameter_constraint_flows_through_recursive_function(self):
        checker = self.analyze(
            "fn countdown(value) { "
            "if value == 0 { return 0 } "
            "else { return countdown(value - 1) }"
            "}"
        )
        self.assertEqual(
            checker.scope.get("countdown").parameters,
            (union_of(INT, FLOAT),),
        )

    def test_struct_method_parameter_constraints_are_inferred(self):
        checker = self.analyze(
            "struct Formatter { "
            "fn format(value) { return upper(value) } "
            "} "
            "let formatter = Formatter()\n"
            'let result = formatter.format("hello")'
        )
        self.assertEqual(
            checker.struct_methods["Formatter"]["format"].parameters,
            (STRING,),
        )

    def test_comparison_with_known_operand_infers_matching_parameter(self):
        checker = self.analyze(
            "fn is_ready(value) { return value < 10 }"
        )
        self.assertEqual(checker.scope.get("is_ready").parameters, (INT,))

    def test_unknown_collection_does_not_infer_index_parameter(self):
        checker = self.analyze(
            "fn item_at(values, index) { return values[index] }"
        )
        self.assertEqual(
            checker.scope.get("item_at").parameters,
            (UNKNOWN, UNKNOWN),
        )

    def test_shadowed_local_does_not_constrain_parameter(self):
        checker = self.analyze(
            'fn passthrough(value, other) { '
            'if true { let value = other\n let adjusted = value + 1 } '
            'return value'
            '}\n'
            'let result = passthrough("text", 5)'
        )
        self.assertEqual(
            checker.scope.get("passthrough").parameters,
            (UNKNOWN, UNKNOWN),
        )

    def test_shadowed_local_does_not_conflict_with_outer_parameter_constraints(self):
        checker = self.analyze(
            'fn normalize(value, other) { '
            'if true { let value = other\n let adjusted = value + 1 } '
            'return upper(value)'
            '}'
        )
        self.assertEqual(
            checker.scope.get("normalize").parameters,
            (STRING, UNKNOWN),
        )

    def test_parameter_reassignment_disables_constraint_inference(self):
        checker = self.analyze(
            'fn change(value) { value = "text"\n return value + 1 }'
        )
        self.assertIs(checker.scope.get("change").parameters[0], UNKNOWN)

    def test_array_push_disables_parameter_constraint_inference(self):
        checker = self.analyze(
            'import string\n'
            'fn append(values) { let text = string.join("", values)\n'
            'push(values, 1)\n return text }'
        )
        self.assertIs(checker.scope.get("append").parameters[0], UNKNOWN)

    def test_array_push_through_local_alias_disables_parameter_constraint_inference(self):
        checker = self.analyze(
            'import string\n'
            'fn append(values) { let text = string.join("", values)\n'
            'let alias = values\n push(alias, 1)\n return text }'
        )
        self.assertIs(checker.scope.get("append").parameters[0], UNKNOWN)

    def test_array_pop_disables_parameter_constraint_inference(self):
        checker = self.analyze(
            'import string\n'
            'fn remove_last(values) { let text = string.join("", values)\n'
            'pop(values)\n return text }'
        )
        self.assertIs(checker.scope.get("remove_last").parameters[0], UNKNOWN)

    def test_list_module_pop_disables_parameter_constraint_inference(self):
        checker = self.analyze(
            'import string\n import list\n'
            'fn remove_last(values) { let text = string.join("", values)\n'
            'list.pop(values)\n return text }'
        )
        self.assertIs(checker.scope.get("remove_last").parameters[0], UNKNOWN)

    def test_list_module_sort_disables_parameter_constraint_inference(self):
        checker = self.analyze(
            'import string\n import list\n'
            'fn sort_values(values) { let text = string.join("", values)\n'
            'list.sort(values)\n return text }'
        )
        self.assertIs(checker.scope.get("sort_values").parameters[0], UNKNOWN)

    def test_list_module_reverse_disables_parameter_constraint_inference(self):
        checker = self.analyze(
            'import string\n import list\n'
            'fn reverse_values(values) { let text = string.join("", values)\n'
            'list.reverse(values)\n return text }'
        )
        self.assertIs(checker.scope.get("reverse_values").parameters[0], UNKNOWN)

    def test_mutating_list_helper_effect_propagates_to_caller(self):
        checker = self.analyze(
            'import string\n import list\n'
            'fn reverse_values(values) { list.reverse(values) }\n'
            'fn format(values) { let text = string.join("", values)\n'
            'reverse_values(values)\n return text }'
        )
        self.assertIs(checker.scope.get("reverse_values").parameters[0], UNKNOWN)
        self.assertIs(checker.scope.get("format").parameters[0], UNKNOWN)

    def test_array_index_assignment_disables_parameter_constraint_inference(self):
        checker = self.analyze(
            'import string\n'
            'fn replace_first(values) { let text = string.join("", values)\n'
            'values[0] = 1\n return text }'
        )
        self.assertIs(checker.scope.get("replace_first").parameters[0], UNKNOWN)

    def test_list_module_push_disables_parameter_constraint_inference(self):
        checker = self.analyze(
            'import string\n import list\n'
            'fn append(values) { let text = string.join("", values)\n'
            'list.push(values, 1)\n return text }'
        )
        self.assertIs(checker.scope.get("append").parameters[0], UNKNOWN)

    def test_known_helper_mutation_disables_caller_parameter_constraint(self):
        checker = self.analyze(
            'import string\n'
            'fn append(values) { push(values, 1) }\n'
            'fn format(values) { let text = string.join("", values)\n'
            'append(values)\n return text }'
        )
        self.assertIs(checker.scope.get("append").parameters[0], UNKNOWN)
        self.assertIs(checker.scope.get("format").parameters[0], UNKNOWN)

    def test_known_helper_alias_mutation_disables_caller_parameter_constraint(self):
        checker = self.analyze(
            'import string\n'
            'fn append(values) { let alias = values\n push(alias, 1) }\n'
            'fn format(values) { let text = string.join("", values)\n'
            'append(values)\n return text }'
        )
        self.assertIs(checker.scope.get("append").parameters[0], UNKNOWN)
        self.assertIs(checker.scope.get("format").parameters[0], UNKNOWN)

    def test_recursive_helper_mutation_effects_reach_callers(self):
        checker = self.analyze(
            'import string\n'
            'fn first(values) { second(values) }\n'
            'fn second(values) { first(values)\n push(values, 1) }\n'
            'fn format(values) { let text = string.join("", values)\n'
            'first(values)\n return text }'
        )
        self.assertIs(checker.scope.get("first").parameters[0], UNKNOWN)
        self.assertIs(checker.scope.get("second").parameters[0], UNKNOWN)
        self.assertIs(checker.scope.get("format").parameters[0], UNKNOWN)

    def test_recursive_struct_method_mutation_effects_reach_callers(self):
        checker = self.analyze(
            'import string\n'
            'struct Mutator { '
            'fn first(values) { self.second(values) } '
            'fn second(values) { self.first(values)\n push(values, 1) } '
            '}\n'
            'fn format(values) { let text = string.join("", values)\n'
            'let worker = Mutator()\n worker.first(values)\n return text }'
        )
        self.assertIs(checker.struct_methods["Mutator"]["first"].parameters[0], UNKNOWN)
        self.assertIs(checker.struct_methods["Mutator"]["second"].parameters[0], UNKNOWN)
        self.assertIs(checker.scope.get("format").parameters[0], UNKNOWN)


    def test_dictionary_index_infers_string_parameter(self):
        checker = self.analyze(
            'fn lookup(key) { let data = {"name": "Ada"}\n return data[key] }'
        )
        self.assertEqual(checker.scope.get("lookup").parameters, (STRING,))

    def test_dictionary_index_assignment_infers_string_parameter(self):
        checker = self.analyze(
            'fn update(key) { let data = {"count": 1}\n data[key] = 2\n return data[key] }'
        )
        self.assertEqual(checker.scope.get("update").parameters, (STRING,))

    def test_array_index_infers_integer_parameter(self):
        checker = self.analyze(
            'fn item_at(index) { let data = [1, 2]\n return data[index] }'
        )
        self.assertEqual(checker.scope.get("item_at").parameters, (INT,))


    def test_branch_rebinding_keeps_ambiguous_parameter_alias_for_mutation(self):
        checker = self.analyze(
            'import string\n'
            'fn append(flag, values) { let alias = []\n'
            'if flag { alias = values } else { alias = [] }\n'
            'let text = string.join("", values)\n'
            'push(alias, 1)\n return text }'
        )
        self.assertIs(checker.scope.get("append").parameters[1], UNKNOWN)


    def test_while_rebinding_keeps_possible_parameter_alias_for_mutation(self):
        checker = self.analyze(
            'import string\n'
            'fn append(flag, values) { let alias = values\n'
            'while flag { alias = [] }\n'
            'let text = string.join("", values)\n'
            'push(alias, 1)\n return text }'
        )
        self.assertIs(checker.scope.get("append").parameters[1], UNKNOWN)

    def test_for_rebinding_keeps_possible_parameter_alias_for_mutation(self):
        checker = self.analyze(
            'import string\n'
            'fn append(items, values) { let alias = values\n'
            'for item in items { alias = [] }\n'
            'let text = string.join("", values)\n'
            'push(alias, 1)\n return text }'
        )
        self.assertIs(checker.scope.get("append").parameters[1], UNKNOWN)

    def test_try_catch_merges_possible_parameter_aliases_for_mutation(self):
        checker = self.analyze(
            'import string\n'
            'fn append(values) { let alias = values\n'
            'try { alias = values } catch (error) { alias = [] }\n'
            'let text = string.join("", values)\n'
            'push(alias, 1)\n return text }'
        )
        self.assertIs(checker.scope.get("append").parameters[0], UNKNOWN)


    def test_recursive_parameter_constraints_propagate_through_three_function_cycle(self):
        checker = self.analyze(
            "fn alpha(flag, value) { if flag { return beta(true, value) } else { return \"a\" } }\n"
            "fn beta(flag, value) { if flag { return gamma(true, value) } else { return \"b\" } }\n"
            "fn gamma(flag, value) { if flag { return upper(value) } else { return alpha(true, value) } }"
        )
        self.assertEqual(checker.scope.get("alpha").parameters[1], STRING)
        self.assertEqual(checker.scope.get("beta").parameters[1], STRING)
        self.assertEqual(checker.scope.get("gamma").parameters[1], STRING)


    def test_recursive_struct_method_constraints_propagate_through_three_method_cycle(self):
        checker = self.analyze(
            'struct Formatter { '
            'fn alpha(flag, value) { if flag { return self.beta(true, value) } else { return "a" } } '
            'fn beta(flag, value) { if flag { return self.gamma(true, value) } else { return "b" } } '
            'fn gamma(flag, value) { if flag { return upper(value) } else { return self.alpha(true, value) } } '
            '}'
        )
        self.assertEqual(checker.struct_methods["Formatter"]["alpha"].parameters[1], STRING)
        self.assertEqual(checker.struct_methods["Formatter"]["beta"].parameters[1], STRING)
        self.assertEqual(checker.struct_methods["Formatter"]["gamma"].parameters[1], STRING)


if __name__ == "__main__":
    unittest.main()
