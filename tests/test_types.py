import unittest

from thangix.types import (
    ANY, BOOL, FLOAT, INT, NULL, STRING, UNKNOWN,
    array_of, dict_of, function_type, is_numeric, literal_type, record_of,
    module_type, struct_type, union_of, MAX_UNION_MEMBERS, MAX_TYPE_DEPTH, Type,
)


class TypeModelTests(unittest.TestCase):
    def test_primitive_types_are_distinct(self):
        self.assertEqual(len({NULL, BOOL, INT, FLOAT, STRING, ANY, UNKNOWN}), 7)

    def test_literal_type_uses_exact_boolean_check(self):
        self.assertIs(literal_type(True), BOOL)
        self.assertIs(literal_type(1), INT)
        self.assertIs(literal_type(1.5), FLOAT)
        self.assertIs(literal_type("x"), STRING)
        self.assertIs(literal_type(None), NULL)

    def test_unsupported_literal_is_dynamic(self):
        self.assertIs(literal_type(object()), ANY)

    def test_array_and_dictionary_types(self):
        self.assertEqual(array_of(INT), array_of(INT))
        self.assertEqual(dict_of(STRING), dict_of(STRING, STRING))
        self.assertEqual(str(array_of(INT)), "Array<Int>")
        self.assertEqual(str(dict_of(INT)), "Dict<String, Int>")

    def test_empty_record_is_distinct_from_generic_dictionary(self):
        empty_record = record_of({})
        self.assertEqual(empty_record.fields, ())
        self.assertIsNone(dict_of(UNKNOWN).fields)
        self.assertNotEqual(empty_record, dict_of(UNKNOWN))

    def test_dictionary_rejects_non_string_key_type(self):
        with self.assertRaises(ValueError):
            dict_of(INT, INT)

    def test_nominal_struct_and_module_types(self):
        self.assertEqual(str(struct_type("Person")), "Struct<Person>")
        self.assertEqual(str(module_type("math")), "Module<math>")

    def test_function_type_keeps_parameter_and_return_types(self):
        value = function_type((INT, STRING), BOOL)
        self.assertEqual(value.parameters, (INT, STRING))
        self.assertIs(value.return_type, BOOL)
        self.assertEqual(str(value), "Function<(Int, String) -> Bool>")

    def test_union_flattens_and_deduplicates(self):
        value = union_of(INT, union_of(STRING, INT), BOOL)
        self.assertEqual(value.arguments, (BOOL, INT, STRING))
        self.assertEqual(value, union_of(STRING, BOOL, INT))

    def test_union_of_no_types_is_unknown(self):
        self.assertIs(union_of(), UNKNOWN)

    def test_any_and_unknown_dominate_union(self):
        self.assertIs(union_of(INT, ANY, STRING), ANY)
        self.assertIs(union_of(INT, UNKNOWN, STRING), UNKNOWN)


    def test_union_growth_is_bounded(self):
        values = [struct_type(f"Type{i}") for i in range(MAX_UNION_MEMBERS + 1)]
        self.assertIs(union_of(*values), ANY)

    def test_any_dominates_unknown_independent_of_order(self):
        self.assertIs(union_of(ANY, UNKNOWN), ANY)
        self.assertIs(union_of(UNKNOWN, ANY), ANY)

    def test_numeric_predicate(self):
        self.assertTrue(is_numeric(INT))
        self.assertTrue(is_numeric(FLOAT))
        self.assertTrue(is_numeric(union_of(INT, FLOAT)))
        self.assertFalse(is_numeric(union_of(INT, STRING)))
        self.assertFalse(is_numeric(BOOL))

    def test_factories_validate_inputs(self):
        with self.assertRaises(TypeError):
            array_of("Int")
        with self.assertRaises(ValueError):
            struct_type("")
        with self.assertRaises(ValueError):
            module_type(None)
        with self.assertRaises(TypeError):
            function_type((INT, "String"), BOOL)


    def test_malformed_composite_types_are_rejected(self):
        malformed = (
            lambda: Type("Array"),
            lambda: Type("Dict", arguments=(INT, STRING)),
            lambda: Type("Function", parameters=(INT,)),
            lambda: Type("Union", arguments=(INT,)),
        )
        for factory in malformed:
            with self.subTest(factory=factory):
                with self.assertRaises(ValueError):
                    factory()

    def test_opaque_extension_type_kinds_remain_supported(self):
        self.assertEqual(str(Type("Custom")), "Custom")

    def test_union_rejects_nested_dynamic_or_duplicate_members(self):
        invalid = (
            lambda: Type("Union", arguments=(INT, Type("Union", arguments=(BOOL, STRING)))),
            lambda: Type("Union", arguments=(INT, ANY)),
            lambda: Type("Union", arguments=(INT, INT)),
        )
        for factory in invalid:
            with self.subTest(factory=factory):
                with self.assertRaises(ValueError):
                    factory()

    def test_type_nesting_has_a_hard_bound(self):
        value = INT
        for _ in range(MAX_TYPE_DEPTH):
            value = array_of(value)
        with self.assertRaises(ValueError):
            array_of(value)


if __name__ == "__main__":
    unittest.main()
