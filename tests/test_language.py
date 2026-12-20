import unittest
from thangix.cli import run_source
from thangix.runtime import RuntimeErrorThangix
from thangix.lexer import LexerError

class ThangixTests(unittest.TestCase):
    def execute(self, source):
        output = []
        run_source(source, output.append)
        return output

    def test_operator_precedence(self):
        self.assertEqual(self.execute("print(2 + 3 * 4)"), ["14"])

    def test_variables_and_assignment(self):
        self.assertEqual(self.execute("let x = 4\nx = x + 3\nprint(x)"), ["7"])

    def test_if_else(self):
        self.assertEqual(self.execute('if 2 > 1 { print("yes") } else { print("no") }'), ["yes"])

    def test_while(self):
        self.assertEqual(self.execute("let i = 1\nwhile i <= 3 { print(i)\ni = i + 1 }"), ["1", "2", "3"])

    def test_literals(self):
        self.assertEqual(self.execute("print(true)\nprint(false)\nprint(null)"), ["true", "false", "null"])

    def test_undefined_variable(self):
        with self.assertRaises(RuntimeErrorThangix):
            self.execute("print(missing)")

    def test_function_and_return(self):
        source = 'fn add(a, b) { return a + b }\nprint(add(7, 5))'
        self.assertEqual(self.execute(source), ["12"])

    def test_recursive_function(self):
        source = 'fn factorial(n) { if n <= 1 { return 1 } return n * factorial(n - 1) }\nprint(factorial(5))'
        self.assertEqual(self.execute(source), ["120"])

    def test_recursive_function_respects_call_depth_limit(self):
        source = (
            'fn recurse(n) { return recurse(n + 1) }\n'
            'fn add(a, b) { return a + b }\n'
            'try { recurse(0) } catch (error) { print("caught") }\n'
            'print(add(2, 3))'
        )
        self.assertEqual(self.execute(source), ["caught", "5"])

    def test_recursive_method_respects_call_depth_limit(self):
        source = (
            'struct Runner { fn recurse(n) { return self.recurse(n + 1) } }\n'
            'let runner = Runner()\n'
            'try { runner.recurse(0) } catch (error) { print("caught") }'
        )
        self.assertEqual(self.execute(source), ["caught"])

    def test_range_rejects_oversized_collection(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "100000 item limit"):
            self.execute("range(100001)")

    def test_push_rejects_oversized_array(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "100000 item limit"):
            self.execute("push(range(100000), 1)")

    def test_string_concatenation_rejects_oversized_result(self):
        source = 'let value = "' + ("a" * 500001) + '" + "' + ("b" * 500000) + '"'
        with self.assertRaisesRegex(RuntimeErrorThangix, "String exceeds 1000000 character limit") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E2007")

    def test_string_literal_rejects_oversized_value(self):
        source = 'print("' + ("x" * 1_000_001) + '")'
        with self.assertRaisesRegex(LexerError, "String literal exceeds 1000000 character limit") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E0005")

    def test_nested_collections_respect_aggregate_item_limit(self):
        source = (
            "let groups = []\n"
            "for i in range(99) { push(groups, range(1000)) }\n"
            "try { push(groups, range(1000)) } catch (error) { print(len(groups)) }"
        )
        self.assertEqual(self.execute(source), ["99"])

    def test_list_module_push_respects_aggregate_item_limit(self):
        source = (
            "import list\n"
            "let groups = []\n"
            "for i in range(99) { list.push(groups, range(1000)) }\n"
            "try { list.push(groups, range(1000)) } catch (error) { print(len(groups)) }"
        )
        self.assertEqual(self.execute(source), ["99"])

    def test_index_assignment_rejects_aggregate_growth_atomically(self):
        source = (
            "let groups = [range(50000), range(49900)]\n"
            "try { groups[0] = range(60000) } catch (error) { print(len(groups[0])) }"
        )
        self.assertEqual(self.execute(source), ["50000"])

    def test_nested_strings_respect_aggregate_character_limit(self):
        source = 'let values = ["' + ("a" * 600_000) + '", "' + ("b" * 500_000) + '"]'
        with self.assertRaisesRegex(RuntimeErrorThangix, "total string character limit"):
            self.execute(source)

    def test_shared_nested_collection_is_counted_once(self):
        self.assertEqual(
            self.execute("let child = range(50000)\nlet parent = [child, child]\nprint(len(parent))"),
            ["2"],
        )

    def test_cyclic_collection_validation_terminates(self):
        self.assertEqual(
            self.execute("let values = [null]\nvalues[0] = values\nprint(len(values))"),
            ["1"],
        )

    def test_nested_value_graph_accepts_maximum_depth(self):
        self.execute(
            "let value = null\n"
            "for i in range(100) { value = [value] }"
        )

    def test_nested_value_graph_rejects_depth_over_limit(self):
        source = (
            "let value = null\n"
            "for i in range(101) { value = [value] }"
        )
        with self.assertRaisesRegex(RuntimeErrorThangix, "100 level nesting depth limit"):
            self.execute(source)

    def test_shared_collection_checks_deepest_reference_path(self):
        source = (
            "let shared = null\n"
            "for i in range(99) { shared = [shared] }\n"
            "let root = [shared, [shared]]"
        )
        with self.assertRaisesRegex(RuntimeErrorThangix, "100 level nesting depth limit"):
            self.execute(source)

    def test_push_self_reference_at_maximum_depth_is_accepted(self):
        source = (
            "let value = null\\n"
            "for i in range(99) { value = [value] }\\n"
            "push(value, value)\\n"
            "print(len(value))"
        )
        self.assertEqual(self.execute(source), ["2"])

    def test_list_module_push_self_reference_at_maximum_depth_is_accepted(self):
        source = (
            "import list\\n"
            "let value = null\\n"
            "for i in range(99) { value = [value] }\\n"
            "list.push(value, value)\\n"
            "print(len(value))"
        )
        self.assertEqual(self.execute(source), ["2"])

    def test_deep_cyclic_collection_validation_terminates(self):
        source = (
            "let value = null\n"
            "for i in range(50) { value = [value] }\n"
            "push(value, value)\n"
            "print(len(value))"
        )
        self.assertEqual(self.execute(source), ["2"])

    def test_function_without_return(self):
        self.assertEqual(self.execute('fn announce() { print("ready") }\nannounce()'), ["ready"])

    def test_function_arity_error(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "expects 2 argument"):
            self.execute("fn add(a, b) { return a + b }\nadd(1)")

    def test_block_scope(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Undefined variable 'inside'"):
            self.execute("if true { let inside = 9 }\nprint(inside)")

    def test_outer_variable_assignment(self):
        self.assertEqual(self.execute("let total = 1\nif true { total = total + 4 }\nprint(total)"), ["5"])

    def test_return_outside_function(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "only be used inside a function"):
            self.execute("return 5")

    def test_function_closure(self):
        source = "let offset = 8\nfn addOffset(value) { return value + offset }\nprint(addOffset(4))"
        self.assertEqual(self.execute(source), ["12"])

    def test_bare_return(self):
        self.assertEqual(self.execute("fn stop() { return }\nprint(stop())"), ["null"])

    def test_array_literal_and_index(self):
        self.assertEqual(self.execute('let values = [10, 20, 30]\nprint(values[0], values[2])'), ["10 30"])

    def test_array_assignment(self):
        self.assertEqual(self.execute('let values = [1, 2]\nvalues[1] = 9\nprint(values[1])'), ["9"])

    def test_dictionary_literal_and_index(self):
        source = 'let user = {"name": "Ada", "age": 12}\nprint(user["name"], user["age"])'
        self.assertEqual(self.execute(source), ["Ada 12"])

    def test_empty_dictionary_and_nested_values(self):
        source = 'let data = {}\ndata["items"] = [1, {"active": true}]\nprint(data["items"][1]["active"])'
        self.assertEqual(self.execute(source), ["true"])

    def test_multiline_dictionary_without_trailing_comma(self):
        source = 'let data = {\n"name": "Ada",\n"score": 10\n}\nprint(data["score"])'
        self.assertEqual(self.execute(source), ["10"])

    def test_dictionary_assignment_and_update(self):
        source = 'let data = {"count": 1}\ndata["count"] = data["count"] + 1\nprint(data["count"])'
        self.assertEqual(self.execute(source), ["2"])

    def test_dictionary_missing_key(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Dictionary key not found"):
            self.execute('let data = {"known": 1}\nprint(data["missing"])')

    def test_dictionary_key_must_be_string(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "key must be a string"):
            self.execute('let data = {"name": 1}\nprint(data[0])')

    def test_dictionary_stringification_and_length(self):
        self.assertEqual(
            self.execute('let data = {"name": "Ada", "active": true}\nprint(data)\nprint(len(data))'),
            ["{'name': Ada, 'active': true}", "2"],
        )

    def test_for_loop_over_dictionary_keys(self):
        self.assertEqual(
            self.execute('let data = {"a": 1, "b": 2}\nfor key in data { print(key) }'),
            ["a", "b"],
        )

    def test_json_parse_dictionary_access(self):
        source = 'import json\nlet user = json.parse("{\\"name\\":\\"Ada\\",\\"score\\":7}")\nprint(user["name"], user["score"])'
        self.assertEqual(self.execute(source), ["Ada 7"])

    def test_nested_arrays(self):
        self.assertEqual(self.execute('let matrix = [[1, 2], [3, 4]]\nprint(matrix[1][0])'), ["3"])

    def test_empty_array(self):
        self.assertEqual(self.execute('let values = []\nprint(values)'), ["[]"])

    def test_array_index_out_of_range(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "out of range"):
            self.execute('let values = [1]\nprint(values[2])')

    def test_array_index_type(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "must be an integer"):
            self.execute('let values = [1]\nprint(values["0"])')

    def test_index_non_array(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "requires an array"):
            self.execute('let value = 3\nprint(value[0])')

    def test_negative_array_index(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "cannot be negative"):
            self.execute('let values = [1]\nprint(values[-1])')

    def test_array_stringification(self):
        self.assertEqual(self.execute('print([true, false, null, [1, 2]])'), ["[true, false, null, [1, 2]]"])

    def test_len_array(self):
        self.assertEqual(self.execute('print(len([1, 2, 3]))'), ["3"])

    def test_len_empty_array(self):
        self.assertEqual(self.execute('print(len([]))'), ["0"])

    def test_len_string(self):
        self.assertEqual(self.execute('print(len("thangix"))'), ["7"])

    def test_push_array(self):
        self.assertEqual(
            self.execute('let values = [1]\nprint(push(values, 2))\nprint(values)'),
            ["2", "[1, 2]"]
        )

    def test_pop_array(self):
        self.assertEqual(
            self.execute('let values = [1, 2]\nprint(pop(values))\nprint(values)'),
            ["2", "[1]"]
        )

    def test_pop_empty_array(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "empty array"):
            self.execute('let values = []\npop(values)')

    def test_array_builtins_reject_non_arrays(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "requires an array"):
            self.execute('push("text", 1)')
        with self.assertRaisesRegex(RuntimeErrorThangix, "requires an array"):
            self.execute('pop(4)')

    def test_len_rejects_unsupported_type(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "array, string, or dictionary"):
            self.execute('len(4)')

    def test_builtin_argument_count(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "expects 1 argument"):
            self.execute('len([1], [2])')
        with self.assertRaisesRegex(RuntimeErrorThangix, "expects 2 argument"):
            self.execute('push([1])')


    def test_for_loop_over_array(self):
        self.assertEqual(self.execute('for item in [2, 4, 6] { print(item) }'), ["2", "4", "6"])

    def test_for_loop_over_string(self):
        self.assertEqual(self.execute('for letter in "ab" { print(letter) }'), ["a", "b"])

    def test_range_one_argument(self):
        self.assertEqual(self.execute('for i in range(3) { print(i) }'), ["0", "1", "2"])

    def test_range_two_arguments(self):
        self.assertEqual(self.execute('for i in range(2, 5) { print(i) }'), ["2", "3", "4"])

    def test_range_three_arguments(self):
        self.assertEqual(self.execute('for i in range(1, 6, 2) { print(i) }'), ["1", "3", "5"])

    def test_range_negative_step(self):
        self.assertEqual(self.execute('for i in range(3, 0, -1) { print(i) }'), ["3", "2", "1"])

    def test_range_rejects_zero_step(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "step cannot be zero"):
            self.execute('range(1, 5, 0)')

    def test_range_rejects_non_integer(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "must be integers"):
            self.execute('range(2.5)')

    def test_range_argument_count(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "1 to 3 argument"):
            self.execute('range()')

    def test_range_result_limit(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "exceeds execution limit"):
            self.execute('range(100001)')

    def test_break_in_while(self):
        source = 'let i = 0\nwhile i < 5 { if i == 3 { break } print(i)\ni = i + 1 }'
        self.assertEqual(self.execute(source), ["0", "1", "2"])

    def test_continue_in_while(self):
        source = 'let i = 0\nwhile i < 5 { i = i + 1\nif i == 3 { continue } print(i) }'
        self.assertEqual(self.execute(source), ["1", "2", "4", "5"])

    def test_break_in_for(self):
        self.assertEqual(self.execute('for i in range(5) { if i == 2 { break } print(i) }'), ["0", "1"])

    def test_continue_in_for(self):
        self.assertEqual(self.execute('for i in range(5) { if i == 2 { continue } print(i) }'), ["0", "1", "3", "4"])

    def test_break_outside_loop(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "inside a loop"):
            self.execute('break')

    def test_continue_outside_loop(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "inside a loop"):
            self.execute('continue')

    def test_break_inside_function_called_from_loop(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "inside a loop"):
            self.execute('fn stop() { break }\nfor i in range(2) { stop() }')

    def test_logical_and_short_circuit(self):
        self.assertEqual(self.execute('print(false and missing)\nprint(true and true)'), ["false", "true"])

    def test_logical_or_short_circuit(self):
        self.assertEqual(self.execute('print(true or missing)\nprint(false or false)'), ["true", "false"])

    def test_logical_operator_precedence(self):
        self.assertEqual(self.execute('print(true or false and false)'), ["true"])

    def test_logical_operators_return_booleans(self):
        self.assertEqual(self.execute('print(1 and 2)\nprint(0 or 3)'), ["true", "true"])

    def test_string_index(self):
        self.assertEqual(self.execute('print("thangix"[0])\nprint("thangix"[6])'), ["t", "x"])

    def test_string_index_out_of_range(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "String index out of range"):
            self.execute('print("a"[1])')

    def test_string_builtins(self):
        self.assertEqual(self.execute('print(upper("Thangix"))\nprint(lower("HELLO"))\nprint(trim("  hi  "))'), ["THANGIX", "hello", "hi"])

    def test_string_search_builtins(self):
        self.assertEqual(self.execute('print(contains("thangix", "ang"))\nprint(starts_with("thangix", "tha"))\nprint(ends_with("thangix", "ix"))'), ["true", "true", "true"])

    def test_string_replace(self):
        self.assertEqual(self.execute('print(replace("one two", "two", "three"))'), ["one three"])

    def test_to_string(self):
        self.assertEqual(self.execute('print(to_string(42))\nprint(to_string(true))'), ["42", "true"])

    def test_to_number(self):
        self.assertEqual(self.execute('print(to_number("42"))\nprint(to_number("3.5"))'), ["42", "3.5"])

    def test_to_number_invalid(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "cannot convert"):
            self.execute('to_number("abc")')

    def test_string_builtin_type_errors(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "requires a string"):
            self.execute("upper(4)")
        with self.assertRaisesRegex(RuntimeErrorThangix, "requires two strings"):
            self.execute('contains("abc", 1)')

    def test_struct_fields_and_instance(self):
        source = "struct Person { name age }\nlet person = Person()\nperson.name = \"Ada\"\nperson.age = 37\nprint(person.name, person.age)"
        self.assertEqual(self.execute(source), ["Ada 37"])

    def test_struct_default_fields_are_null(self):
        self.assertEqual(self.execute("struct Item { value }\nlet item = Item()\nprint(item.value)"), ["null"])

    def test_struct_method_and_self(self):
        source = "struct Person { name fn introduce() { print(self.name) } }\nlet person = Person()\nperson.name = \"Thangix\"\nperson.introduce()"
        self.assertEqual(self.execute(source), ["Thangix"])

    def test_struct_method_parameters_and_return(self):
        source = "struct Calculator { fn add(a, b) { return a + b } }\nlet calc = Calculator()\nprint(calc.add(4, 5))"
        self.assertEqual(self.execute(source), ["9"])

    def test_struct_instances_are_independent(self):
        source = "struct Box { value }\nlet a = Box()\nlet b = Box()\na.value = 1\nb.value = 2\nprint(a.value, b.value)"
        self.assertEqual(self.execute(source), ["1 2"])

    def test_struct_constructor_rejects_arguments(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "expects 0 constructor"):
            self.execute("struct Item { value }\nItem(1)")

    def test_struct_undefined_property(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Undefined property"):
            self.execute("struct Item { value }\nlet item = Item()\nprint(item.missing)")

    def test_struct_undefined_method(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Undefined method"):
            self.execute("struct Item { value }\nlet item = Item()\nitem.missing()")

    def test_struct_property_assignment_requires_instance(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Only struct instances"):
            self.execute("let value = 1\nvalue.name = 2")

    def test_struct_method_arity(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "expects 2 argument"):
            self.execute("struct Calc { fn add(a, b) { return a + b } }\nlet c = Calc()\nc.add(1)")


    def test_throw_and_catch_string(self):
        source = 'try { throw "invalid input" } catch (error) { print(error) }'
        self.assertEqual(self.execute(source), ["invalid input"])

    def test_throw_preserves_original_value(self):
        source = 'try { throw 42 } catch (error) { print(error + 1) }'
        self.assertEqual(self.execute(source), ["43"])

    def test_catch_runtime_error_message(self):
        source = 'try { print(missing_value) } catch (error) { print(error) }'
        self.assertEqual(self.execute(source), ["Undefined variable 'missing_value'"])

    def test_nested_try_catch(self):
        source = 'try { try { throw "inner" } catch (inner) { throw inner + " outer" } } catch (error) { print(error) }'
        self.assertEqual(self.execute(source), ["inner outer"])

    def test_throw_from_function_is_catchable(self):
        source = 'fn fail() { throw "function failed" }\ntry { fail() } catch (error) { print(error) }'
        self.assertEqual(self.execute(source), ["function failed"])

    def test_uncaught_throw_preserves_multiple_function_stack_frames(self):
        source = (
            'fn inner() { throw "failure" }\n'
            'fn middle() { inner() }\n'
            'fn outer() { middle() }\n'
            'outer()'
        )
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E2010")
        self.assertEqual(
            [frame[0] for frame in caught.exception.stack_trace],
            ["inner", "middle", "outer"],
        )

    def test_try_catch_does_not_swallow_return(self):
        source = 'fn value() { try { return 7 } catch (error) { return 0 } }\nprint(value())'
        self.assertEqual(self.execute(source), ["7"])

    def test_try_catch_does_not_swallow_loop_control(self):
        source = 'for i in [1, 2, 3] { try { if i == 2 { break } print(i) } catch (error) { print("caught") } }'
        self.assertEqual(self.execute(source), ["1"])

    def test_catch_variable_has_local_scope(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Undefined variable 'error'"):
            self.execute('try { throw "x" } catch (error) { print(error) }\nprint(error)')

    def test_error_in_catch_block_propagates(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Undefined variable 'missing'"):
            self.execute('try { throw "first" } catch (error) { print(missing) }')

    def test_uncaught_throw_reports_value(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Uncaught throw: 99"):
            self.execute('throw 99')

    def test_for_loop_rejects_non_iterable(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "array, string, or dictionary"):
            self.execute('for x in 5 { print(x) }')

if __name__ == "__main__":
    unittest.main()
