import unittest
import tempfile
from pathlib import Path
from thangix.cli import run_source
from thangix.runtime import RuntimeErrorThangix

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
        with self.assertRaisesRegex(RuntimeErrorThangix, "array or string"):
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

    def test_for_loop_rejects_non_iterable(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "array or string"):
            self.execute('for x in 5 { print(x) }')

    def test_named_module_import_and_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'math.thx').write_text('export fn add(a, b) { return a + b }', encoding='utf-8')
            main = root / 'main.thx'
            main.write_text('import { add } from "./math"\nprint(add(10, 20))', encoding='utf-8')
            output = []
            from thangix.cli import run_source
            run_source(main.read_text(encoding='utf-8'), output.append, main)
            self.assertEqual(output, ['30'])

    def test_module_private_names_are_not_imported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'data.thx').write_text('let hidden = 3\nexport let visible = 7', encoding='utf-8')
            main = root / 'main.thx'
            main.write_text('import { hidden } from "./data"\nprint(hidden)', encoding='utf-8')
            from thangix.cli import run_source
            with self.assertRaisesRegex(RuntimeErrorThangix, 'does not export'):
                run_source(main.read_text(encoding='utf-8'), lambda value: None, main)

    def test_circular_module_import_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a.thx').write_text('import { b } from "./b"\nexport let a = 1', encoding='utf-8')
            (root / 'b.thx').write_text('import { a } from "./a"\nexport let b = 2', encoding='utf-8')
            main = root / 'main.thx'
            main.write_text('import { a } from "./a"', encoding='utf-8')
            from thangix.cli import run_source
            with self.assertRaisesRegex(RuntimeErrorThangix, 'Circular import'):
                run_source(main.read_text(encoding='utf-8'), lambda value: None, main)

    def test_module_is_executed_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'counter.thx').write_text('print("loaded")\nexport let value = 9', encoding='utf-8')
            main = root / 'main.thx'
            main.write_text('import { value } from "./counter"\nimport { value } from "./counter"', encoding='utf-8')
            output = []
            from thangix.cli import run_source
            run_source(main.read_text(encoding='utf-8'), output.append, main)
            self.assertEqual(output, ['loaded'])
if __name__ == "__main__":
    unittest.main()
