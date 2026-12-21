import unittest

from thangix import parser as ast
from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.type_checker import TypeAnalysisError, TypeChecker, TypeScope, analyze_types, infer_expression
from thangix.types import ANY, BOOL, FLOAT, INT, NULL, STRING, UNKNOWN, array_of, dict_of, record_of, union_of


def parse_expression(source):
    program = Parser(Lexer("let result = " + source).tokenize()).parse()
    return program.statements[0].statement.initializer


class ExpressionTypeInferenceTests(unittest.TestCase):
    def infer(self, source, scope=None):
        return infer_expression(parse_expression(source), scope=scope)

    def test_primitive_literals(self):
        self.assertIs(self.infer("true"), BOOL)
        self.assertIs(self.infer("12"), INT)
        self.assertIs(self.infer("1.5"), FLOAT)
        self.assertIs(self.infer('"text"'), STRING)

    def test_array_infers_union_of_elements(self):
        value = self.infer('[1, 2.5, "x"]')
        self.assertEqual(value.kind, "Array")
        self.assertEqual(str(value.arguments[0]), "Union<Float, Int, String>")

    def test_empty_array_has_unknown_element_type(self):
        self.assertEqual(self.infer("[]"), array_of(UNKNOWN))

    def test_dictionary_infers_union_of_values(self):
        value = self.infer('{"a": 1, "b": "x"}')
        self.assertEqual(value.kind, "Dict")
        self.assertEqual(str(value.arguments[1]), "Union<Int, String>")

    def test_numeric_arithmetic_and_promotion(self):
        self.assertIs(self.infer("1 + 2"), INT)
        self.assertIs(self.infer("1 + 2.0"), FLOAT)
        self.assertIs(self.infer("4 / 2"), FLOAT)
        self.assertIs(self.infer("5 % 2"), INT)

    def test_string_concatenation(self):
        self.assertIs(self.infer('"a" + "b"'), STRING)

    def test_comparison_and_logical_operators_return_bool(self):
        self.assertIs(self.infer("1 < 2"), BOOL)
        self.assertIs(self.infer("true and false"), BOOL)
        self.assertIs(self.infer('1 == "1"'), BOOL)

    def test_unary_operators(self):
        self.assertIs(self.infer("-2"), INT)
        self.assertIs(self.infer("!0"), BOOL)

    def test_rejects_incompatible_addition(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.infer('1 + "x"')
        self.assertEqual(caught.exception.code, "E5101")

    def test_rejects_non_numeric_unary_minus(self):
        with self.assertRaises(TypeAnalysisError):
            self.infer('-"x"')

    def test_rejects_non_integer_array_index(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.infer('[1, 2][1.5]')
        self.assertEqual(caught.exception.code, "E5102")

    def test_array_string_and_dictionary_indexing(self):
        self.assertIs(self.infer("[1, 2][0]"), INT)
        self.assertIs(self.infer('"abc"[0]'), STRING)
        self.assertIs(self.infer('{"a": 1}["a"]'), INT)

    def test_dictionary_literal_preserves_value_type_per_key(self):
        source = (
            'let user = {"name": "Ada", "scores": [10, 9], "active": true}\n'
            'print(user["name"] + "!")\n'
            'print(user["scores"][1] + 1)\n'
            'print(user["active"] and true)'
        )
        self.assertIsNotNone(analyze_types(Parser(Lexer(source).tokenize()).parse()))

    def test_empty_dictionary_assignment_infers_first_key_type(self):
        source = 'let data = {}\ndata["score"] = 100'
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("data"), record_of({"score": INT}))
        self.assertIs(checker._expression(parse_expression('data["score"]')), INT)

    def test_redefining_binding_clears_function_return_alias_summaries(self):
        scope = TypeScope()
        scope.define("captured", array_of(INT))
        scope.define("alias", array_of(INT))
        scope.define("reader", UNKNOWN)
        previous_id = scope.binding_ids["captured"]
        scope.binding_alias_sources["alias"] = ("binding", previous_id)
        scope.function_return_aliases["reader"] = (
            "ambiguous",
            (("binding", previous_id), ("fresh", None)),
        )

        scope.define("captured", array_of(STRING))

        self.assertNotIn("alias", scope.binding_alias_sources)
        self.assertNotIn("reader", scope.function_return_aliases)
        self.assertIs(scope.get("captured").arguments[0], STRING)

    def test_dictionary_key_assignment_preserves_generic_value_type(self):
        scope = TypeScope()
        scope.define("values", dict_of(INT))
        scope.assign_dict_key("values", "new", STRING)
        self.assertEqual(scope.get("values"), dict_of(union_of(INT, STRING)))

    def test_dictionary_assignment_tracks_new_and_updated_keys(self):
        self.analyze_source(
            'let user = {"name": "Ada"}\n'
            'user["level"] = 3\n'
            'print(user["level"] + 1)\n'
            'user["name"] = "Grace"\n'
            'print(user["name"] + "!")'
        )

    def test_dynamic_dictionary_key_uses_union_of_values(self):
        self.analyze_source(
            'let user = {"name": "Ada", "scores": [10]}\n'
            'let key = "name"\n'
            'let value = user[key]'
        )

    def test_dictionary_key_precision_survives_nested_indexing(self):
        self.analyze_source(
            'let data = {"profile": {"scores": [4, 5]}}\n'
            'print(data["profile"]["scores"][0] + 1)'
        )

    def test_dynamic_key_assignment_to_empty_dictionary_infers_value_type(self):
        source = (
            'let data = {}\n'
            'let key = "score"\n'
            'data[key] = 100\n'
            'print(data["score"] + 1)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("data"), dict_of(INT))
        self.assertIs(checker._expression(parse_expression('data["score"]')), INT)

    def test_dictionary_rejects_non_string_key(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.infer('{"a": 1}[0]')
        self.assertEqual(caught.exception.code, "E5102")

    def test_unknown_and_any_remain_permissive(self):
        self.assertIs(self.infer('value + "x"', {"value": UNKNOWN}), UNKNOWN)
        self.assertIs(self.infer('value + "x"', {"value": ANY}), UNKNOWN)

    def test_statement_analysis_tracks_immutable_bindings(self):
        program = Parser(Lexer('let count = 1\nprint(count + 2)').tokenize()).parse()
        self.assertIs(analyze_types(program), program)

    def test_reassignment_widens_conflicting_types(self):
        program = Parser(Lexer('let value = 1\nvalue = "text"\nprint(value + 2)').tokenize()).parse()
        self.assertIs(analyze_types(program), program)

    def test_for_loop_infers_array_element_type(self):
        program = Parser(Lexer('for item in [1, 2] { print(item + 1) }').tokenize()).parse()
        self.assertIs(analyze_types(program), program)


    def test_index_assignment_widens_array_element_type(self):
        program = Parser(Lexer(
            'let values = [1]\nvalues[0] = "x"\nprint(values[0] + 2)'
        ).tokenize()).parse()
        with self.assertRaises(TypeAnalysisError) as caught:
            analyze_types(program)
        self.assertEqual(caught.exception.code, "E5101")

    def test_index_assignment_widens_dictionary_value_type(self):
        program = Parser(Lexer(
            'let values = {"a": 1}\nvalues["a"] = "x"\nprint(values["a"] + 2)'
        ).tokenize()).parse()
        with self.assertRaises(TypeAnalysisError) as caught:
            analyze_types(program)
        self.assertEqual(caught.exception.code, "E5101")

    def test_array_mutation_widens_all_direct_aliases(self):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(
            'let values = [1]\n'
            'let alias = values\n'
            'push(alias, "text")'
        ).tokenize()).parse())
        expected = array_of(union_of(INT, STRING))
        self.assertEqual(checker.scope.get("values"), expected)
        self.assertEqual(checker.scope.get("alias"), expected)

    def test_dictionary_mutation_widens_all_direct_aliases(self):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(
            'let values = {"a": 1}\n'
            'let alias = values\n'
            'alias["b"] = "text"'
        ).tokenize()).parse())
        expected = record_of({"a": INT, "b": STRING})
        self.assertEqual(checker.scope.get("values"), expected)
        self.assertEqual(checker.scope.get("alias"), expected)

    def test_alias_reassignment_tracks_new_collection_identity(self):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(
            'let values = [1]\n'
            'let other = [2]\n'
            'let alias = other\n'
            'alias = values\n'
            'push(alias, "text")'
        ).tokenize()).parse())
        widened = array_of(union_of(INT, STRING))
        self.assertEqual(checker.scope.get("values"), widened)
        self.assertEqual(checker.scope.get("alias"), widened)
        self.assertEqual(checker.scope.get("other"), array_of(INT))

    def test_rebinding_alias_to_new_collection_detaches_identity(self):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(
            'let values = [1]\n'
            'let alias = values\n'
            'alias = [2]\n'
            'push(alias, "text")'
        ).tokenize()).parse())
        self.assertEqual(checker.scope.get("values"), array_of(INT))
        self.assertEqual(checker.scope.get("alias"), array_of(union_of(INT, STRING)))

    def test_nested_collection_alias_invalidates_parent_type(self):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(
            'let matrix = [[1]]\n'
            'let row = matrix[0]\n'
            'push(row, "text")'
        ).tokenize()).parse())
        self.assertIs(checker.scope.get("matrix"), ANY)
        self.assertIs(checker.scope.get("row"), ANY)

    def test_struct_field_collection_alias_invalidates_field_type(self):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(
            'struct Box { items }\n'
            'let box = Box()\n'
            'box.items = [1]\n'
            'let alias = box.items\n'
            'push(alias, "text")'
        ).tokenize()).parse())
        self.assertIs(checker.struct_field_types["Box"]["items"], UNKNOWN)
        self.assertIs(checker.scope.get("alias"), ANY)

    def test_collection_alias_widening_is_isolated_in_function_snapshot(self):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(
            'let values = [1]\n'
            'fn mutate() { let alias = values\n'
            'push(alias, "text")\n return values }'
        ).tokenize()).parse())
        self.assertEqual(checker.scope.get("values"), array_of(INT))
        self.assertEqual(
            checker.scope.get("mutate").return_type,
            array_of(union_of(INT, STRING)),
        )

    def test_function_mutation_effect_invalidates_caller_aliases(self):
        source = (
            'fn append_text(items) { push(items, "text") }\n'
            'let values = [1]\n'
            'let sibling = values\n'
            'append_text(values)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)
        self.assertIs(checker.scope.get("sibling"), ANY)

    def test_unknown_dynamic_call_invalidates_mutable_argument_aliases(self):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(
            'let mutate = dynamic_value\n'
            'let values = [1]\n'
            'let alias = values\n'
            'mutate(values)'
        ).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)
        self.assertIs(checker.scope.get("alias"), ANY)

    def test_forwarded_function_mutation_effect_invalidates_caller_aliases(self):
        source = (
            'fn append_text(items) { push(items, "text") }\n'
            'fn forward(items) { append_text(items) }\n'
            'let values = [1]\n'
            'forward(values)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)

    def test_unsupported_ast_statement_has_type_diagnostic(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            analyze_types(ast.Block([object()]))
        self.assertEqual(caught.exception.code, "E5199")
        self.assertIn("Unsupported statement", str(caught.exception))

    def test_unsupported_ast_expression_has_type_diagnostic(self):
        program = ast.Block([ast.ExpressionStatement(object())])
        with self.assertRaises(TypeAnalysisError) as caught:
            analyze_types(program)
        self.assertEqual(caught.exception.code, "E5199")
        self.assertIn("Unsupported expression", str(caught.exception))

    def test_type_error_has_statement_location(self):
        program = Parser(Lexer('let value = 1\nprint(value + "x")').tokenize()).parse()
        with self.assertRaises(TypeAnalysisError) as caught:
            analyze_types(program)
        self.assertEqual(caught.exception.code, "E5101")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))


    def analyze_source(self, source):
        return analyze_types(Parser(Lexer(source).tokenize()).parse())

    def test_builtin_signatures_infer_return_types(self):
        program = Parser(Lexer(
            'let size = len([1, 2])\n'
            'let text = upper("abc")\n'
            'let number = to_number("12")'
        ).tokenize()).parse()
        self.assertIs(analyze_types(program), program)

    def test_builtin_signature_rejects_wrong_argument_type(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source('upper(42)')
        self.assertEqual(caught.exception.code, "E5104")

    def test_builtin_signature_rejects_wrong_arity(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source('len()')
        self.assertEqual(caught.exception.code, "E5103")

    def test_builtin_push_widens_array_element_type(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source('let values = [1]\npush(values, "text")\nprint(values[0] + 1)')
        self.assertEqual(caught.exception.code, "E5101")

    def test_standard_module_signatures_validate_arguments(self):
        self.analyze_source('import math\nlet root = math.sqrt(9)\nprint(root + 1)')
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source('import math\nmath.sqrt("nine")')
        self.assertEqual(caught.exception.code, "E5104")

    def test_numeric_union_is_accepted_by_numeric_signatures(self):
        self.analyze_source(
            'import math\n'
            'let value = to_number("9")\n'
            'let root = math.sqrt(value)'
        )

    def test_standard_module_constants_have_types(self):
        self.analyze_source('import math\nlet pi = math.pi\nprint(pi + 1)')

    def test_unknown_standard_module_member_is_rejected(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source('import math\nmath.not_real()')
        self.assertEqual(caught.exception.code, "E5105")

    def test_function_return_type_is_inferred(self):
        self.analyze_source(
            'fn answer() { return 42 }\n'
            'let result = answer()\n'
            'print(result + 1)'
        )

    def test_function_return_type_infers_later_captured_binding(self):
        source = (
            'fn read_value() { return value + 1 }\n'
            'let value = 7\n'
            'let result = read_value()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("read_value").return_type, INT)
        self.assertIs(checker.scope.get("result"), INT)

    def test_function_return_type_uses_local_variable_inference(self):
        source = (
            'fn answer() { let value = 0\n value = 42\n return value }\n'
            'let result = answer()\n'
            'print(result + 1)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("answer").return_type, INT)
        self.assertIs(checker.scope.get("result"), INT)

    def test_function_return_type_does_not_add_null_when_try_and_catch_return(self):
        source = (
            'fn choose() {\n'
            'try { return 1 } catch (error) { return "x" }\n'
            '}\n'
            'let result = choose()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("choose").return_type, union_of(INT, STRING))
        self.assertEqual(checker.scope.get("result"), union_of(INT, STRING))

    def test_function_return_type_includes_null_when_only_try_branch_returns(self):
        source = (
            'fn choose() {\n'
            'try { return 1 } catch (error) { print(error) }\n'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("choose").return_type, union_of(INT, NULL))

    def test_function_return_type_unions_local_values_from_branches(self):
        source = (
            'fn choose(flag) {\n'
            'if flag { let value = 1\n return value } else { let value = "x"\n return value }\n'
            '}\n'
            'let result = choose(true)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("choose").return_type, union_of(INT, STRING))

    def test_function_return_type_excludes_unreachable_returns(self):
        source = (
            'fn choose() { return 1\n return "unreachable" }\n'
            'let result = choose()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("choose").return_type, INT)
        self.assertIs(checker.scope.get("result"), INT)

    def test_function_return_type_excludes_null_when_other_branch_throws(self):
        source = (
            'fn choose(flag) {\n'
            'if flag { return 1 } else { throw "failure" }\n'
            '}\n'
            'let result = choose(true)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("choose").return_type, INT)
        self.assertIs(checker.scope.get("result"), INT)

    def test_function_return_type_stops_after_exhaustive_try_catch(self):
        source = (
            'fn choose() {\n'
            'try { return 1 } catch (error) { throw error }\n'
            'return "unreachable"\n'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("choose").return_type, INT)

    def test_user_function_unknown_parameter_accepts_typed_arguments(self):
        self.analyze_source(
            'fn identity(value) { return value }\n'
            'let result = identity(12)'
        )

    def test_function_return_can_use_imported_module_signature(self):
        self.analyze_source(
            'import math\n'
            'fn root() { return math.sqrt(9) }\n'
            'let value = root()\n'
            'print(value + 1)'
        )

    def test_module_function_cannot_be_used_as_a_value(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source('import math\nlet operation = math.sqrt')
        self.assertEqual(caught.exception.code, "E5105")

    def test_function_call_checks_arity(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source('fn identity(value) { return value }\nidentity()')
        self.assertEqual(caught.exception.code, "E5103")

    def test_struct_method_return_type_is_inferred(self):
        self.analyze_source(
            'struct Counter {\n'
            'fn value() { return 7 }\n'
            '}\n'
            'let counter = Counter()\n'
            'let result = counter.value()\n'
            'print(result + 1)'
        )

    def test_struct_method_can_read_declared_self_field(self):
        source = (
            'struct Counter { let value fn read() { return self.value } }\n'
            'let counter = Counter()\n'
            'let result = counter.read()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("result"), NULL)

    def test_struct_method_rejects_unknown_self_field_read(self):
        source = 'struct Counter { let value fn read() { return self.missing } }'
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source(source)
        self.assertEqual(caught.exception.code, "E5105")

    def test_struct_method_rejects_unknown_self_field_write(self):
        source = 'struct Counter { let value fn update() { self.missing = 1 } }'
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source(source)
        self.assertEqual(caught.exception.code, "E5105")

    def test_struct_method_rejects_unknown_self_method(self):
        source = 'struct Counter { let value fn read() { return self.missing() } }'
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source(source)
        self.assertEqual(caught.exception.code, "E5105")

    def test_unknown_struct_method_is_rejected(self):
        with self.assertRaises(TypeAnalysisError) as caught:
            self.analyze_source(
                'struct Counter { fn value() { return 1 } }\n'
                'let counter = Counter()\n'
                'counter.missing()'
            )
        self.assertEqual(caught.exception.code, "E5105")

    def test_outer_scope_assignment_widens_binding(self):
        program = Parser(Lexer(
            'let value = 1\n'
            'if true { value = "text" }'
        ).tokenize()).parse()
        checker = TypeChecker()
        checker.analyze(program)
        self.assertEqual(checker.scope.get("value"), ANY)


    def test_function_return_type_includes_null_when_if_has_no_else(self):
        source = (
            'fn choose(flag) { if flag { return 1 } }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("choose").return_type, union_of(INT, NULL))

    def test_function_return_type_includes_null_when_loop_may_not_run(self):
        source = (
            'fn choose(flag) { while flag { return 1 } }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("choose").return_type, union_of(INT, NULL))

    def test_function_return_type_excludes_returns_after_nested_terminating_if(self):
        source = (
            'fn choose() { '
            'if true { if true { return 1 } else { return 2 } } '
            'else { return 3 } '
            'return "unreachable"'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("choose").return_type, INT)

    def test_function_return_type_is_unknown_when_all_paths_throw(self):
        source = (
            'fn fail(flag) { '
            'if flag { throw "left" } else { throw "right" }'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("fail").return_type, UNKNOWN)

    def test_function_return_type_includes_null_when_try_catch_can_fall_through(self):
        source = (
            'fn choose() { '
            'try { return 1 } catch (error) { print(error) }'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("choose").return_type, union_of(INT, NULL))

    def test_function_return_type_unions_returns_from_loop_and_following_path(self):
        source = (
            'fn choose(flag) { '
            'while flag { return 1 } '
            'return "after"'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("choose").return_type, union_of(INT, STRING))



    def test_function_parameters_remain_unknown_in_v1(self):
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(
            'fn identity(value) { return value }'
        ).tokenize()).parse())
        signature = checker.scope.get("identity")
        self.assertEqual(signature.parameters, (UNKNOWN,))
        self.assertIs(signature.return_type, UNKNOWN)

    def test_direct_recursive_return_inference_uses_base_case_type(self):
        source = (
            'fn countdown(n) { '
            'if n == 0 { return 0 } else { return countdown(n - 1) }'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("countdown").return_type, INT)

    def test_mutually_recursive_return_inference_unions_base_case_types(self):
        source = (
            'fn first(flag) { '
            'if flag { return 1 } else { return second(false) }'
            '}\n'
            'fn second(flag) { '
            'if flag { return "x" } else { return first(false) }'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        expected = union_of(INT, STRING)
        self.assertEqual(checker.scope.get("first").return_type, expected)
        self.assertEqual(checker.scope.get("second").return_type, expected)


    def test_forward_call_to_later_function_infers_return_type(self):
        source = (
            'fn caller() { return callee() }\n'
            'fn callee() { return 7 }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("caller").return_type, INT)
        self.assertIs(checker.scope.get("callee").return_type, INT)

    def test_call_to_previously_declared_function_infers_return_type(self):
        source = (
            'fn callee() { return 7 }\n'
            'fn caller() { return callee() }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("caller").return_type, INT)


    def test_reverse_declared_acyclic_chain_infers_all_return_types(self):
        source = (
            'fn first() { return second() }\n'
            'fn second() { return third() }\n'
            'fn third() { return "ready" }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        for name in ("first", "second", "third"):
            self.assertIs(checker.scope.get(name).return_type, STRING)

    def test_diamond_dependencies_infer_consistently(self):
        source = (
            'fn left() { return shared() }\n'
            'fn right() { return shared() }\n'
            'fn combine() { return left() + right() }\n'
            'fn shared() { return 3 }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        for name in ("left", "right", "combine", "shared"):
            self.assertIs(checker.scope.get(name).return_type, INT)

    def test_recursive_dependency_component_remains_unknown(self):
        source = (
            'fn first() { return second() }\n'
            'fn second() { return third() }\n'
            'fn third() { return first() }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        for name in ("first", "second", "third"):
            self.assertIs(checker.scope.get(name).return_type, UNKNOWN)

    def test_parameter_shadowing_does_not_create_dependency(self):
        source = (
            'fn target() { return 7 }\n'
            'fn caller(target) { return target() }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("caller").return_type, UNKNOWN)

    def test_local_shadowing_does_not_create_dependency(self):
        source = (
            'fn target() { return 7 }\n'
            'fn caller() { let target = 1\n return target() }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("caller").return_type, UNKNOWN)

    def test_function_inference_snapshots_captured_scope(self):
        source = (
            'let shared = 1\n'
            'fn mutate() { shared = "changed"\n return shared }\n'
            'fn read() { return shared }\n'
            'let result = read()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("mutate").return_type, ANY)
        self.assertIs(checker.scope.get("read").return_type, INT)
        self.assertIs(checker.scope.get("shared"), INT)
        self.assertIs(checker.scope.get("result"), INT)

    def test_collection_widening_is_isolated_between_function_snapshots(self):
        source = (
            'let values = [1]\n'
            'fn mutate() { push(values, "x")\n return values }\n'
            'fn read() { return values }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("mutate").return_type, array_of(union_of(INT, STRING)))
        self.assertEqual(checker.scope.get("read").return_type, array_of(INT))
        self.assertEqual(checker.scope.get("values"), array_of(INT))


    def test_caller_of_recursive_component_remains_unknown(self):
        source = (
            'fn recursive() { return recursive() }\n'
            'fn caller() { return recursive() }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("recursive").return_type, UNKNOWN)
        self.assertIs(checker.scope.get("caller").return_type, UNKNOWN)

    def test_builtin_call_does_not_create_user_function_dependency(self):
        source = (
            'fn caller() { return len([1]) }\n'
            'fn len() { return "user function" }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("caller").return_type, INT)

    def test_struct_constructor_does_not_create_function_dependency(self):
        source = (
            'struct Thing {}\n'
            'fn caller() { return Thing() }'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("caller").return_type.kind, "Struct")


    def test_struct_method_forward_call_infers_return_type(self):
        source = (
            'struct Counter {\n'
            'fn first() { return self.second() }\n'
            'fn second() { return 7 }\n'
            '}\n'
            'let counter = Counter()\n'
            'let result = counter.first()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_methods["Counter"]["first"].return_type, INT)
        self.assertIs(checker.struct_methods["Counter"]["second"].return_type, INT)
        self.assertIs(checker.scope.get("result"), INT)

    def test_recursive_struct_method_component_remains_unknown(self):
        source = (
            'struct Counter {\n'
            'fn first() { return self.second() }\n'
            'fn second() { return self.first() }\n'
            '}\n'
            'let counter = Counter()\n'
            'let result = counter.first()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_methods["Counter"]["first"].return_type, UNKNOWN)
        self.assertIs(checker.struct_methods["Counter"]["second"].return_type, UNKNOWN)
        self.assertIs(checker.scope.get("result"), UNKNOWN)


    def test_struct_method_chain_infers_independent_of_declaration_order(self):
        source = (
            'struct Pipeline {\n'
            'fn first() { return self.second() }\n'
            'fn second() { return self.third() }\n'
            'fn third() { return "done" }\n'
            '}\n'
            'let pipeline = Pipeline()\n'
            'let result = pipeline.first()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        for name in ("first", "second", "third"):
            self.assertIs(checker.struct_methods["Pipeline"][name].return_type, STRING)
        self.assertIs(checker.scope.get("result"), STRING)

    def test_struct_method_caller_of_recursive_method_remains_unknown(self):
        source = (
            'struct Counter {\n'
            'fn caller() { return self.recursive() }\n'
            'fn recursive() { return self.recursive() }\n'
            '}\n'
            'let counter = Counter()\n'
            'let result = counter.caller()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_methods["Counter"]["recursive"].return_type, UNKNOWN)
        self.assertIs(checker.struct_methods["Counter"]["caller"].return_type, UNKNOWN)
        self.assertIs(checker.scope.get("result"), UNKNOWN)


    def test_direct_recursive_function_infers_base_case_return_type(self):
        source = (
            'fn countdown(n) {\n'
            'if n == 0 { return 1 } else { return countdown(n - 1) }\n'
            '}\n'
            'let result = countdown(3)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("countdown").return_type, INT)
        self.assertIs(checker.scope.get("result"), INT)

    def test_mutually_recursive_functions_infer_base_case_return_types(self):
        source = (
            'fn first(n) {\n'
            'if n == 0 { return 1 } else { return second(n - 1) }\n'
            '}\n'
            'fn second(n) {\n'
            'if n == 0 { return 2 } else { return first(n - 1) }\n'
            '}\n'
            'let result = first(4)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first").return_type, INT)
        self.assertIs(checker.scope.get("second").return_type, INT)
        self.assertIs(checker.scope.get("result"), INT)

    def test_recursive_function_without_concrete_base_return_remains_unknown(self):
        source = 'fn recursive() { return recursive() }'
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("recursive").return_type, UNKNOWN)

    def test_caller_of_recursive_function_with_base_case_infers_return_type(self):
        source = (
            'fn recursive(n) {\n'
            'if n == 0 { return "done" } else { return recursive(n - 1) }\n'
            '}\n'
            'fn caller() { return recursive(2) }\n'
            'let result = caller()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("recursive").return_type, STRING)
        self.assertIs(checker.scope.get("caller").return_type, STRING)
        self.assertIs(checker.scope.get("result"), STRING)

    def test_recursive_struct_method_infers_base_case_return_type(self):
        source = (
            'struct Counter {\n'
            'fn count(n) {\n'
            'if n == 0 { return 7 } else { return self.count(n - 1) }\n'
            '}\n'
            '}\n'
            'let counter = Counter()\n'
            'let result = counter.count(3)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_methods["Counter"]["count"].return_type, INT)
        self.assertIs(checker.scope.get("result"), INT)

    def test_mutually_recursive_struct_methods_infer_base_case_return_types(self):
        source = (
            'struct Counter {\n'
            'fn first(n) {\n'
            'if n == 0 { return "done" } else { return self.second(n - 1) }\n'
            '}\n'
            'fn second(n) {\n'
            'if n == 0 { return "done" } else { return self.first(n - 1) }\n'
            '}\n'
            '}\n'
            'let counter = Counter()\n'
            'let result = counter.first(3)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_methods["Counter"]["first"].return_type, STRING)
        self.assertIs(checker.struct_methods["Counter"]["second"].return_type, STRING)
        self.assertIs(checker.scope.get("result"), STRING)


    def test_returned_captured_collection_alias_widens_original_binding(self):
        source = (
            'let values = [1]\n'
            'fn get_values() { return values }\n'
            'let alias = get_values()\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            checker.scope.get("values"),
            array_of(union_of(INT, STRING)),
        )

    def test_returned_collection_alias_through_helper_widens_original_binding(self):
        source = (
            'let values = [1]\n'
            'fn get_values() { return values }\n'
            'fn forward_values() { return get_values() }\n'
            'let alias = forward_values()\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            checker.scope.get("values"),
            array_of(union_of(INT, STRING)),
        )


    def test_returned_parameter_alias_widens_original_binding(self):
        source = (
            'fn identity(value) { return value }\n'
            'let values = [1]\n'
            'let alias = identity(values)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            checker.scope.get("values"),
            array_of(union_of(INT, STRING)),
        )

    def test_returned_parameter_alias_through_helper_widens_original_binding(self):
        source = (
            'fn identity(value) { return value }\n'
            'fn forward(value) { return identity(value) }\n'
            'let values = [1]\n'
            'let alias = forward(values)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            checker.scope.get("values"),
            array_of(union_of(INT, STRING)),
        )

    def test_same_captured_alias_returned_from_branches_is_preserved(self):
        source = (
            'let values = [1]\n'
            'fn get_values(flag) {\n'
            '  if flag { return values } else { return values }\n'
            '}\n'
            'let alias = get_values(true)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            checker.scope.get("values"),
            array_of(union_of(INT, STRING)),
        )

    def test_fresh_collection_return_does_not_alias_unrelated_binding(self):
        source = (
            'let values = [1]\n'
            'fn fresh() { return [2] }\n'
            'let alias = fresh()\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("values"), array_of(INT))


    def test_distinct_returned_aliases_invalidate_all_possible_sources(self):
        source = (
            'let first = [1]\n'
            'let second = [2]\n'
            'fn choose(flag) { if flag { return first } else { return second } }\n'
            'let alias = choose(true)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)
        self.assertIs(checker.scope.get("alias"), ANY)

    def test_fresh_and_captured_return_paths_invalidate_captured_source(self):
        source = (
            'let values = [1]\n'
            'fn choose(flag) { if flag { return values } else { return [2] } }\n'
            'let alias = choose(true)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)
        self.assertIs(checker.scope.get("alias"), ANY)

    def test_nested_collection_return_invalidates_parent_binding(self):
        source = (
            'let matrix = [[1]]\n'
            'fn get_row() { return matrix[0] }\n'
            'let row = get_row()\n'
            'push(row, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("matrix"), ANY)
        self.assertIs(checker.scope.get("row"), ANY)

    def test_nested_captured_collection_return_through_local_alias_invalidates_parent(self):
        source = (
            'let matrix = [[1]]\n'
            'fn get_row() { let row = matrix[0]\n return row }\n'
            'let row = get_row()\n'
            'push(row, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("matrix"), ANY)


    def test_nested_collection_return_from_parameter_invalidates_parent_binding(self):
        source = (
            'fn get_row(matrix) { return matrix[0] }\n'
            'let matrix = [[1]]\n'
            'let row = get_row(matrix)\n'
            'push(row, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("matrix"), ANY)
        self.assertIs(checker.scope.get("row"), ANY)

    def test_nested_collection_return_from_parameter_through_helper_invalidates_parent(self):
        source = (
            'fn get_row(matrix) { return matrix[0] }\n'
            'fn forward(matrix) { return get_row(matrix) }\n'
            'let matrix = [[1]]\n'
            'let row = forward(matrix)\n'
            'push(row, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("matrix"), ANY)
        self.assertIs(checker.scope.get("row"), ANY)

    def test_nested_parameter_alias_survives_local_forwarding(self):
        source = (
            'fn get_row(matrix) { let row = matrix[0]\n return row }\n'
            'let matrix = [[1]]\n'
            'let row = get_row(matrix)\n'
            'push(row, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("matrix"), ANY)

    def test_ambiguous_nested_parameter_returns_invalidate_all_parent_arguments(self):
        source = (
            'fn choose_row(flag, first, second) {\n'
            '  if flag { return first[0] } else { return second[0] }\n'
            '}\n'
            'let first = [[1]]\n'
            'let second = [[2]]\n'
            'let row = choose_row(true, first, second)\n'
            'push(row, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)


    def test_deep_nested_parameter_return_survives_local_alias(self):
        source = (
            'fn get_cell(matrix) { let row = matrix[0]\n return row[0] }\n'
            'let matrix = [[[1]]]\n'
            'let cell = get_cell(matrix)\n'
            'push(cell, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("matrix"), ANY)


    def test_nested_collection_return_from_local_binding_is_fresh(self):
        source = (
            'let values = [1]\n'
            'fn fresh_row() { let local = [[2]]\n return local[0] }\n'
            'let row = fresh_row()\n'
            'push(row, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("values"), array_of(INT))


    def test_scalar_index_return_does_not_invalidate_unrelated_collections(self):
        source = (
            'let values = [1]\n'
            'let text = "abc"\n'
            'fn first_char() { return text[0] }\n'
            'let character = first_char()\n'
            'push(values, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            checker.scope.get("values"),
            array_of(union_of(INT, STRING)),
        )


    def test_shadowed_local_collection_return_does_not_alias_outer_binding(self):
        source = (
            'let values = [1]\n'
            'fn fresh() { let values = [2]\n return values }\n'
            'let alias = fresh()\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("values"), array_of(INT))


    def test_ambiguous_alias_invalidation_respects_shadowed_binding_identity(self):
        source = (
            'let first = [1]\n'
            'let second = [2]\n'
            'let local_result = [3]\n'
            'fn choose(flag) { if flag { return first } else { return second } }\n'
            'if true {\n'
            '  let first = [3]\n'
            '  let alias = choose(true)\n'
            '  push(alias, "text")\n'
            '  local_result = first\n'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)

        self.assertEqual(checker.scope.get("local_result"), array_of(INT))

    def test_ambiguous_parameter_return_alias_invalidates_each_argument_source(self):
        source = (
            'fn choose(flag, first, second) {\n'
            '  if flag { return first } else { return second }\n'
            '}\n'
            'let first = [1]\n'
            'let second = [2]\n'
            'let alias = choose(true, first, second)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)


    def test_parameter_alias_through_local_identity_binding_is_preserved(self):
        source = (
            'fn identity(value) { return value }\n'
            'fn forward(value) { let alias = identity(value)\n return alias }\n'
            'let values = [1]\n'
            'let alias = forward(values)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            checker.scope.get("values"),
            array_of(union_of(INT, STRING)),
        )


    def test_captured_return_alias_through_local_binding_is_preserved(self):
        source = (
            'let values = [1]\n'
            'fn get_values() { return values }\n'
            'fn forward() { let alias = get_values()\n return alias }\n'
            'let result = forward()\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            checker.scope.get("values"),
            array_of(union_of(INT, STRING)),
        )

    def test_ambiguous_return_alias_provenance_survives_local_forwarding(self):
        source = (
            'let first = [1]\n'
            'let second = [2]\n'
            'fn choose(flag) { if flag { return first } else { return second } }\n'
            'fn forward(flag) { let alias = choose(flag)\n return alias }\n'
            'let result = forward(true)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)


    def test_struct_method_returning_collection_invalidates_field_alias(self):
        source = (
            'struct Box { let items fn get_items() { return self.items } }\n'
            'let box = Box()\n'
            'box.items = [1]\n'
            'let alias = box.get_items()\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_field_types["Box"]["items"], UNKNOWN)
        self.assertIs(checker.scope.get("alias"), ANY)

    def test_recursive_return_alias_uses_conservative_invalidation(self):
        source = (
            'let values = [1]\n'
            'fn get_values(flag) { if flag { return values } else { return get_values(true) } }\n'
            'let alias = get_values(false)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)


    def test_ambiguous_return_invalidation_clears_alias_provenance(self):
        source = (
            'let values = [1]\n'
            'let copy = values\n'
            'fn choose(flag) { if flag { return values } else { return [2] } }\n'
            'let result = choose(true)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)
        self.assertIs(checker.scope.get("copy"), ANY)
        self.assertNotIn("copy", checker.scope.binding_alias_sources)


    def test_returned_alias_mutation_widens_all_existing_aliases(self):
        captured = (
            'let values = [1]\n'
            'let sibling = values\n'
            'fn get_values() { return values }\n'
            'let returned = get_values()\n'
            'push(returned, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(captured).tokenize()).parse())
        expected = array_of(union_of(INT, STRING))
        self.assertEqual(checker.scope.get("values"), expected)
        self.assertEqual(checker.scope.get("sibling"), expected)

        parameter = (
            'fn identity(value) { return value }\n'
            'let values = [1]\n'
            'let sibling = values\n'
            'let returned = identity(values)\n'
            'push(returned, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(parameter).tokenize()).parse())
        self.assertEqual(checker.scope.get("values"), expected)
        self.assertEqual(checker.scope.get("sibling"), expected)



    def test_index_assignment_mutation_effect_invalidates_caller_aliases(self):
        source = (
            'fn replace_first(items) { items[0] = "text" }\n'
            'let values = [1]\n'
            'let sibling = values\n'
            'replace_first(values)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)
        self.assertIs(checker.scope.get("sibling"), ANY)

    def test_forwarded_dictionary_index_assignment_invalidates_caller(self):
        source = (
            'fn replace_value(items) { items["key"] = "text" }\n'
            'fn forward(items) { replace_value(items) }\n'
            'let values = {"key": 1}\n'
            'forward(values)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)


    def test_nested_index_assignment_mutation_invalidates_caller_aliases(self):
        source = (
            'fn replace_nested(items) { items[0][0] = "text" }\n'
            'let values = [[1]]\n'
            'let sibling = values\n'
            'replace_nested(values)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)
        self.assertIs(checker.scope.get("sibling"), ANY)


    def test_function_mutation_of_struct_field_collection_invalidates_field_type(self):
        source = (
            'struct Box { items }\n'
            'fn mutate(box) { push(box.items, "text") }\n'
            'let box = Box()\n'
            'box.items = [1]\n'
            'mutate(box)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_field_types["Box"]["items"], UNKNOWN)


    def test_function_struct_field_reassignment_propagates_mutation(self):
        source = (
            'struct Box { items }\n'
            'fn set_items(box) { box.items = [2] }\n'
            'let box = Box()\n'
            'box.items = [1]\n'
            'set_items(box)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_field_types["Box"]["items"], UNKNOWN)

    def test_struct_method_receiver_mutation_propagates_to_callsite(self):
        source = (
            'struct Box { items fn mutate() { self.items = [2] } }\n'
            'let box = Box()\n'
            'box.items = [1]\n'
            'box.mutate()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_field_types["Box"]["items"], UNKNOWN)


    def test_function_mutation_of_struct_array_element_invalidates_fields(self):
        source = (
            'struct Box { items }\n'
            'fn set_items(box) { box.items = [2] }\n'
            'let boxes = [Box()]\n'
            'boxes[0].items = [1]\n'
            'set_items(boxes[0])'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_field_types["Box"]["items"], UNKNOWN)

    def test_struct_method_mutation_of_array_element_invalidates_fields(self):
        source = (
            'struct Box { items fn mutate() { self.items = [2] } }\n'
            'let boxes = [Box()]\n'
            'boxes[0].items = [1]\n'
            'boxes[0].mutate()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_field_types["Box"]["items"], UNKNOWN)


    def test_union_normalization_flattens_deduplicates_and_orders(self):
        self.assertEqual(
            union_of(INT, union_of(STRING, INT), STRING),
            union_of(INT, STRING),
        )

    def test_union_dynamic_precedence_is_explicit(self):
        self.assertIs(union_of(INT, UNKNOWN), UNKNOWN)
        self.assertIs(union_of(UNKNOWN, ANY), ANY)
        self.assertIs(union_of(ANY, UNKNOWN), ANY)

    def test_union_overflow_falls_back_to_any(self):
        from thangix.types import MAX_UNION_MEMBERS, Type
        values = tuple(Type(f"Custom{i}") for i in range(MAX_UNION_MEMBERS + 1))
        self.assertIs(union_of(*values), ANY)

    def test_mutable_collection_assignability_is_covariant(self):
        checker = TypeChecker()
        self.assertTrue(
            checker._assignable(
                array_of(INT),
                array_of(union_of(INT, STRING)),
            )
        )
        self.assertFalse(
            checker._assignable(
                array_of(union_of(INT, STRING)),
                array_of(INT),
            )
        )
        self.assertTrue(
            checker._assignable(
                dict_of(INT),
                dict_of(union_of(INT, STRING)),
            )
        )

    def test_dynamic_types_are_assignable_but_not_equivalent(self):
        checker = TypeChecker()
        self.assertTrue(checker._assignable(ANY, array_of(INT)))
        self.assertTrue(checker._assignable(UNKNOWN, array_of(INT)))
        self.assertNotEqual(ANY, UNKNOWN)

    def test_function_mutating_covariant_collection_invalidates_caller(self):
        source = (
            'fn replace_first(values) { values[0] = "text" }\n'
            'let values = [1]\n'
            'replace_first(values)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)


    def test_rebinding_function_copies_new_return_alias_summary(self):
        source = (
            'let values = [1]\n'
            'fn get_values() { return values }\n'
            'fn fresh() { return [2] }\n'
            'if true { get_values = fresh }\n'
            'let alias = get_values()\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("values"), array_of(INT))
        self.assertEqual(
            checker.scope.get("alias"),
            array_of(union_of(INT, STRING)),
        )


    def test_rebinding_function_from_struct_field_clears_stale_return_alias_summary(self):
        source = (
            'let values = [1]\n'
            'fn get_values() { return values }\n'
            'fn fresh_values() { return [2] }\n'
            'struct Holder { reader }\n'
            'let holder = Holder()\n'
            'holder.reader = fresh_values\n'
            'let reader = get_values\n'
            'reader = holder.reader'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        # Struct fields include their runtime-initialized Null value, so rebinding
        # an existing Function variable from this field is conservatively widened to Any.
        self.assertIs(checker.scope.get("reader"), ANY)
        self.assertNotIn("reader", checker.scope.function_return_aliases)

    def test_rebinding_function_from_method_call_clears_stale_return_alias_summary(self):
        source = (
            'let values = [1]\n'
            'fn get_values() { return values }\n'
            'fn fresh_values() { return [2] }\n'
            'struct Holder { reader fn make_reader() { return self.reader } }\n'
            'let holder = Holder()\n'
            'holder.reader = fresh_values\n'
            'let reader = get_values\n'
            'reader = holder.make_reader()'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        # Struct fields include their runtime-initialized Null value, so rebinding
        # an existing Function variable from this field is conservatively widened to Any.
        self.assertIs(checker.scope.get("reader"), ANY)
        self.assertNotIn("reader", checker.scope.function_return_aliases)


    def test_rebinding_function_from_factory_clears_stale_return_alias_summary(self):
        source = (
            'let values = [1]\n'
            'fn get_values() { return values }\n'
            'fn fresh_values() { return [2] }\n'
            'fn make_fresh_reader() { return fresh_values }\n'
            'let reader = get_values\n'
            'reader = make_fresh_reader()\n'
            'let alias = reader()\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertNotIn("reader", checker.scope.function_return_aliases)
        self.assertIs(checker.scope.get("values"), ANY)


    def test_rebinding_captured_collection_clears_old_alias_provenance(self):
        source = (
            'let values = [1]\n'
            'fn get_values() { return values }\n'
            'let alias = get_values()\n'
            'if true {\n'
            '  fn forward() { return alias }\n'
            '  values = [2]\n'
            '  let result = forward()\n'
            '  push(result, "text")\n'
            '}'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("values"), array_of(INT))
        self.assertEqual(
            checker.scope.get("alias"),
            array_of(union_of(INT, STRING)),
        )


    def test_returned_local_alias_merges_branch_rebindings(self):
        source = (
            'let first = [1]\n'
            'let second = [2]\n'
            'fn choose(flag) {\n'
            '  let selected = first\n'
            '  if flag { selected = second }\n'
            '  return selected\n'
            '}\n'
            'let result = choose(true)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)
        self.assertIs(checker.scope.get("result"), ANY)


    def test_returned_local_alias_merges_loop_rebindings(self):
        source = (
            'let first = [1]\n'
            'let second = [2]\n'
            'fn choose(flag) {\n'
            '  let selected = first\n'
            '  while flag { selected = second }\n'
            '  return selected\n'
            '}\n'
            'let result = choose(true)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)

    def test_returned_local_alias_merges_for_rebindings(self):
        source = (
            'let first = [1]\n'
            'let second = [2]\n'
            'let items = [1]\n'
            'fn choose(items) {\n'
            '  let selected = first\n'
            '  for item in items { selected = second }\n'
            '  return selected\n'
            '}\n'
            'let result = choose(items)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)

    def test_returned_local_alias_merges_try_catch_rebindings(self):
        source = (
            'let first = [1]\n'
            'let second = [2]\n'
            'fn choose() {\n'
            '  let selected = first\n'
            '  try { selected = second } catch (error) { selected = first }\n'
            '  return selected\n'
            '}\n'
            'let result = choose()\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)


    def test_recursive_nested_parameter_return_invalidates_parent_collection(self):
        source = (
            'fn get_row(flag, matrix) {\n'
            '  if flag { return matrix[0] } else { return get_row(true, matrix) }\n'
            '}\n'
            'let matrix = [[1]]\n'
            'let row = get_row(false, matrix)\n'
            'push(row, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("matrix"), ANY)
        self.assertIs(checker.scope.get("row"), ANY)

    def test_recursive_return_alias_with_swapped_arguments_invalidates_both_sources(self):
        source = (
            'fn choose(flag, first, second) {\n'
            '  if flag { return first } else { return choose(true, second, first) }\n'
            '}\n'
            'let first = [1]\n'
            'let second = [2]\n'
            'let result = choose(false, first, second)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)


    def test_recursive_alias_summaries_converge_across_three_function_cycle(self):
        source = (
            'fn alpha(flag, first, second, third) {\n'
            '  if flag { return first } else { return beta(true, second, third, first) }\n'
            '}\n'
            'fn beta(flag, first, second, third) {\n'
            '  if flag { return second } else { return gamma(true, third, first, second) }\n'
            '}\n'
            'fn gamma(flag, first, second, third) {\n'
            '  if flag { return third } else { return alpha(true, first, second, third) }\n'
            '}\n'
            'let first = [1]\n'
            'let second = [2]\n'
            'let third = [3]\n'
            'let result = alpha(false, first, second, third)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)
        self.assertIs(checker.scope.get("third"), ANY)


class TypeCheckerRobustnessTests(unittest.TestCase):
    def test_nested_type_error_reports_exact_statement_location(self):
        source = (
            "fn validate() {\n"
            "  if true {\n"
            '    let value = 1 + "invalid"\n'
            "  }\n"
            "}\n"
        )
        with self.assertRaises(TypeAnalysisError) as caught:
            TypeChecker().analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(caught.exception.code, "E5101")
        self.assertEqual((caught.exception.line, caught.exception.column), (3, 5))

    def test_recursion_limit_becomes_a_type_diagnostic(self):
        expression = ast.Literal(1)
        for _ in range(2000):
            expression = ast.Unary("-", expression)
        program = ast.Block([ast.Located(ast.Let("value", expression), 7, 9)])
        with self.assertRaises(TypeAnalysisError) as caught:
            TypeChecker().analyze(program)
        self.assertEqual(caught.exception.code, "E5198")
        self.assertEqual((caught.exception.line, caught.exception.column), (7, 9))





    def test_nested_recursive_function_alias_invalidates_captured_collection(self):
        source = (
            'let values = [1]\n'
            'fn outer(flag) {\n'
            '  fn inner(value) {\n'
            '    if value { return values } else { return inner(true) }\n'
            '  }\n'
            '  return inner(flag)\n'
            '}\n'
            'let result = outer(false)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)
        self.assertIs(checker.scope.get("result"), ANY)



    def test_nested_mutual_recursion_converges_swapped_parameter_aliases(self):
        source = (
            'let first = [1]\n'
            'let second = [2]\n'
            'fn outer(flag) {\n'
            '  fn alpha(value, left, right) {\n'
            '    if value { return left } else { return beta(true, right, left) }\n'
            '  }\n'
            '  fn beta(value, left, right) {\n'
            '    if value { return left } else { return alpha(true, right, left) }\n'
            '  }\n'
            '  return alpha(flag, first, second)\n'
            '}\n'
            'let result = outer(false)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)
        self.assertIs(checker.scope.get("result"), ANY)



    def test_recursive_three_function_cycle_propagates_parameter_mutation_effect(self):
        source = (
            'fn alpha(flag, items) { if flag { return beta(true, items) } else { return null } }\n'
            'fn beta(flag, items) { if flag { return gamma(true, items) } else { return null } }\n'
            'fn gamma(flag, items) { if flag { push(items, "text") } else { return alpha(true, items) } }\n'
            'let values = [1]\n'
            'let sibling = values\n'
            'alpha(true, values)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("values"), ANY)
        self.assertIs(checker.scope.get("sibling"), ANY)



    def test_recursive_mutation_effect_follows_swapped_parameter_position(self):
        source = (
            'fn alpha(flag, left, right) { if flag { return beta(true, right, left) } else { return null } }\n'
            'fn beta(flag, left, right) { if flag { push(left, "text") } else { return alpha(true, right, left) } }\n'
            'let first = [1]\n'
            'let second = [2]\n'
            'let second_alias = second\n'
            'alpha(true, first, second)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(checker.scope.get("first"), array_of(INT))
        self.assertIs(checker.scope.get("second"), ANY)
        self.assertIs(checker.scope.get("second_alias"), ANY)



    def test_recursive_struct_method_collection_return_is_conservative(self):
        source = (
            'struct Box { items fn get_items(flag) { if flag { return self.items } else { return self.get_items(true) } } }\n'
            'let box = Box()\n'
            'box.items = [1]\n'
            'let alias = box.get_items(false)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.struct_field_types["Box"]["items"], UNKNOWN)
        self.assertIs(checker.scope.get("alias"), ANY)


    def test_struct_method_returning_parameter_preserves_collection_alias(self):
        source = (
            'struct Box { fn identity(items) { return items } }\n'
            'let box = Box()\n'
            'let values = [1]\n'
            'let alias = box.identity(values)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        expected = union_of(INT, STRING)
        self.assertEqual(checker.scope.get("values"), array_of(expected))
        self.assertIs(checker.scope.get("alias"), ANY)


    def test_struct_method_forwarding_preserves_parameter_return_alias(self):
        source = (
            'struct Box { '
            'fn relay(items) { return self.identity(items) } '
            'fn identity(items) { return items } '
            '}\n'
            'let box = Box()\n'
            'let values = [1]\n'
            'let alias = box.relay(values)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        expected = union_of(INT, STRING)
        self.assertEqual(checker.scope.get("values"), array_of(expected))
        self.assertIs(checker.scope.get("alias"), ANY)


    def test_recursive_struct_method_cycle_converges_parameter_return_alias(self):
        source = (
            'struct Box { '
            'fn alpha(flag, items) { '
            'if flag { return self.beta(false, items) } else { return items } '
            '} '
            'fn beta(flag, items) { '
            'if flag { return self.alpha(false, items) } else { return items } '
            '} '
            '}\n'
            'let box = Box()\n'
            'let values = [1]\n'
            'let alias = box.alpha(true, values)\n'
            'push(alias, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        expected = union_of(INT, STRING)
        self.assertEqual(checker.scope.get("values"), array_of(expected))
        self.assertIs(checker.scope.get("alias"), ANY)



    def test_recursive_struct_method_alias_converges_with_swapped_parameters(self):
        source = (
            'struct Box { '
            'fn alpha(flag, first, second) { '
            'if flag { return first } else { return self.beta(false, second, first) } '
            '} '
            'fn beta(flag, first, second) { '
            'if flag { return first } else { return self.alpha(false, second, first) } '
            '} '
            '}\n'
            'let box = Box()\n'
            'let first = [1]\n'
            'let second = [2]\n'
            'let result = box.alpha(false, first, second)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)
        self.assertIs(checker.scope.get("result"), ANY)

    def test_struct_method_nested_parameter_return_invalidates_parent_collection(self):
        source = (
            'struct Box { fn first_row(matrix) { return matrix[0] } }\n'
            'let box = Box()\n'
            'let matrix = [[1]]\n'
            'let row = box.first_row(matrix)\n'
            'push(row, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("matrix"), ANY)
        self.assertIs(checker.scope.get("row"), ANY)


    def test_recursive_struct_method_aliases_converge_across_three_method_cycle(self):
        source = (
            'struct Box { '
            'fn alpha(flag, first, second, third) { '
            'if flag { return first } else { return self.beta(false, second, third, first) } '
            '} '
            'fn beta(flag, first, second, third) { '
            'if flag { return first } else { return self.gamma(false, third, first, second) } '
            '} '
            'fn gamma(flag, first, second, third) { '
            'if flag { return third } else { return self.alpha(false, first, second, third) } '
            '} '
            '}\n'
            'let box = Box()\n'
            'let first = [1]\n'
            'let second = [2]\n'
            'let third = [3]\n'
            'let result = box.alpha(false, first, second, third)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            tuple(checker.scope.get(name) for name in ("first", "second", "third")),
            (ANY, ANY, ANY),
        )

    def test_recursive_struct_method_nested_aliases_invalidate_all_parent_collections(self):
        source = (
            'struct Box { '
            'fn alpha(flag, first, second) { '
            'if flag { return first[0] } else { return self.beta(true, second, first) } '
            '} '
            'fn beta(flag, first, second) { '
            'if flag { return first[0] } else { return self.alpha(true, second, first) } '
            '} '
            '}\n'
            'let box = Box()\n'
            'let first = [[1]]\n'
            'let second = [[2]]\n'
            'let result = box.alpha(false, first, second)\n'
            'push(result, "text")'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertIs(checker.scope.get("first"), ANY)
        self.assertIs(checker.scope.get("second"), ANY)
        self.assertIs(checker.scope.get("result"), ANY)



    def test_recursive_method_mutation_effect_and_return_alias_converge_together(self):
        source = (
            'struct Box { cache '
            'fn alpha(flag, items) { '
            'if flag { push(self.cache, "inside"); return self.beta(false, items) } '
            'else { return items } '
            '} '
            'fn beta(flag, items) { '
            'if flag { return self.alpha(false, items) } else { return items } '
            '} '
            '}\\n'
            'let box = Box()\\n'
            'box.cache = [0]\\n'
            'let values = [1]\\n'
            'let alias = box.alpha(false, values)\\n'
            'push(alias, 2.5)'
        )
        checker = TypeChecker()
        checker.analyze(Parser(Lexer(source).tokenize()).parse())
        self.assertEqual(
            checker.scope.get("values"),
            array_of(union_of(INT, FLOAT)),
        )
        self.assertIs(checker.scope.get("alias"), ANY)
        self.assertIs(checker.struct_field_types["Box"]["cache"], UNKNOWN)


if __name__ == "__main__":
    unittest.main()
