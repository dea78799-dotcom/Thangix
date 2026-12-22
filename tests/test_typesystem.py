import unittest

from thangix.typesystem import (
    ANY,
    BOOL,
    FLOAT,
    INT,
    NEVER,
    NULL,
    STRING,
    UNKNOWN,
    FunctionType,
    GenericType,
    StructType,
    UnionType,
    make_union,
)


class TypeSystemRepresentationTests(unittest.TestCase):
    def test_primitive_types_have_stable_names(self):
        self.assertEqual(str(INT), "Int")
        self.assertEqual(str(FLOAT), "Float")
        self.assertEqual(str(BOOL), "Bool")
        self.assertEqual(str(STRING), "String")
        self.assertEqual(str(NULL), "Null")
        self.assertEqual(str(ANY), "Any")
        self.assertEqual(str(UNKNOWN), "Unknown")
        self.assertEqual(str(NEVER), "Never")

    def test_generic_type_formats_nested_arguments(self):
        value = GenericType("Array", (GenericType("Map", (STRING, INT)),))
        self.assertEqual(str(value), "Array<Map<String, Int>>")

    def test_function_type_formats_parameters_and_return_type(self):
        value = FunctionType((INT, STRING), BOOL)
        self.assertEqual(str(value), "Function<(Int, String), Bool>")

    def test_struct_type_formats_name(self):
        self.assertEqual(str(StructType("Point")), "Struct<Point>")

    def test_union_flattens_nested_unions_and_deduplicates(self):
        value = make_union(INT, make_union(STRING, INT), BOOL)
        self.assertEqual(str(value), "Bool | Int | String")
        self.assertEqual(value, make_union(STRING, BOOL, INT))

    def test_union_has_deterministic_order(self):
        self.assertEqual(str(make_union(STRING, INT, FLOAT)), "Float | Int | String")

    def test_union_recursively_normalizes_directly_nested_unions(self):
        nested = UnionType((INT, UnionType((STRING, BOOL))))
        self.assertEqual(str(make_union(nested)), "Bool | Int | String")

    def test_union_any_inside_nested_union_collapses_to_any(self):
        nested = UnionType((INT, UnionType((STRING, ANY))))
        self.assertIs(make_union(nested), ANY)

    def test_union_collapses_when_any_is_present(self):
        self.assertEqual(make_union(INT, ANY), ANY)

    def test_single_member_union_returns_member(self):
        self.assertIs(make_union(INT, INT), INT)

    def test_empty_union_is_never(self):
        self.assertIs(make_union(), NEVER)

    def test_type_values_are_immutable(self):
        value = GenericType("Array", (INT,))
        with self.assertRaises((AttributeError, TypeError)):
            value.name = "Map"

    def test_invalid_generic_name_is_rejected(self):
        with self.assertRaises(ValueError):
            GenericType("", (INT,))

    def test_invalid_struct_name_is_rejected(self):
        with self.assertRaises(ValueError):
            StructType("")


if __name__ == "__main__":
    unittest.main()
