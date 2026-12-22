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


class TypeInferenceTests(unittest.TestCase):
    def test_infers_literal_types_without_bool_becoming_int(self):
        from thangix.parser import Literal
        from thangix.inference import infer_expression

        self.assertEqual(infer_expression(Literal(True)), BOOL)
        self.assertEqual(infer_expression(Literal(7)), INT)
        self.assertEqual(infer_expression(Literal(2.5)), FLOAT)
        self.assertEqual(infer_expression(Literal("text")), STRING)
        self.assertEqual(infer_expression(Literal(None)), NULL)

    def test_infers_variable_from_supplied_type_environment(self):
        from thangix.parser import Variable
        from thangix.inference import infer_expression

        self.assertEqual(infer_expression(Variable("count"), {"count": INT}), INT)
        self.assertEqual(infer_expression(Variable("missing"), {}), UNKNOWN)

    def test_infers_homogeneous_and_heterogeneous_arrays(self):
        from thangix.parser import ArrayLiteral, Literal
        from thangix.inference import infer_expression

        self.assertEqual(
            infer_expression(ArrayLiteral([Literal(1), Literal(2)])),
            GenericType("Array", (INT,)),
        )
        self.assertEqual(
            infer_expression(ArrayLiteral([Literal(1), Literal("x")])),
            GenericType("Array", (make_union(INT, STRING),)),
        )
        self.assertEqual(
            infer_expression(ArrayLiteral([])),
            GenericType("Array", (UNKNOWN,)),
        )

    def test_infers_dictionary_value_union(self):
        from thangix.parser import DictionaryLiteral, Literal
        from thangix.inference import infer_expression

        value = DictionaryLiteral([("age", Literal(12)), ("name", Literal("Ada"))])
        self.assertEqual(
            infer_expression(value),
            GenericType("Map", (STRING, make_union(INT, STRING))),
        )

    def test_infers_unary_and_binary_operator_results(self):
        from thangix.parser import Binary, Literal, Unary
        from thangix.inference import infer_expression

        self.assertEqual(infer_expression(Unary("-", Literal(3))), INT)
        self.assertEqual(infer_expression(Unary("!", Literal(True))), BOOL)
        self.assertEqual(infer_expression(Binary(Literal(1), "+", Literal(2))), INT)
        self.assertEqual(infer_expression(Binary(Literal(1), "/", Literal(2))), FLOAT)
        self.assertEqual(infer_expression(Binary(Literal("a"), "+", Literal("b"))), STRING)
        self.assertEqual(infer_expression(Binary(Literal(1), "<", Literal(2))), BOOL)
        self.assertEqual(infer_expression(Binary(Literal(True), "and", Literal(False))), BOOL)

    def test_unsupported_or_dynamic_operator_types_remain_unknown(self):
        from thangix.parser import Binary, Literal
        from thangix.inference import infer_expression

        self.assertEqual(infer_expression(Binary(Literal(1), "+", Literal("x"))), UNKNOWN)
        self.assertEqual(infer_expression(Binary(Literal(1), "*", Literal(True))), UNKNOWN)

    def test_infers_indexed_array_dictionary_and_string_values(self):
        from thangix.parser import ArrayLiteral, DictionaryLiteral, Index, Literal
        from thangix.inference import infer_expression

        self.assertEqual(
            infer_expression(Index(ArrayLiteral([Literal(1), Literal(2)]), Literal(0))),
            INT,
        )
        self.assertEqual(
            infer_expression(
                Index(DictionaryLiteral([("name", Literal("Ada"))]), Literal("name"))
            ),
            STRING,
        )
        self.assertEqual(infer_expression(Index(Literal("abc"), Literal(0))), STRING)

    def test_inference_handles_incomplete_generic_shapes_safely(self):
        from thangix.parser import Index, Literal, Variable
        from thangix.inference import infer_expression

        malformed_array = GenericType("Array", ())
        self.assertEqual(
            infer_expression(Index(Variable("items"), Literal(0)),
                             {"items": malformed_array}),
            UNKNOWN,
        )


if __name__ == "__main__":
    unittest.main()
