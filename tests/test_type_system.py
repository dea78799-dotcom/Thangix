import unittest

from thangix.type_system import (
    ANY, BOOL, FLOAT, INT, NUMBER, STRING, UNKNOWN,
    Type, common_type, is_assignable,
)


class TypeModelTests(unittest.TestCase):
    def test_integer_and_float_widen_to_number(self):
        self.assertTrue(is_assignable(INT, NUMBER))
        self.assertTrue(is_assignable(FLOAT, NUMBER))
        self.assertFalse(is_assignable(NUMBER, INT))

    def test_bool_is_not_assignable_to_integer(self):
        self.assertFalse(is_assignable(BOOL, INT))
        self.assertFalse(is_assignable(INT, BOOL))

    def test_any_is_explicitly_permissive(self):
        self.assertTrue(is_assignable(STRING, ANY))
        self.assertTrue(is_assignable(ANY, INT))

    def test_unknown_does_not_claim_a_precise_type(self):
        self.assertFalse(is_assignable(UNKNOWN, INT))
        self.assertFalse(is_assignable(INT, UNKNOWN))

    def test_array_types_are_invariant(self):
        self.assertTrue(is_assignable(Type("Array", (INT,)), Type("Array", (INT,))))
        self.assertFalse(is_assignable(Type("Array", (INT,)), Type("Array", (NUMBER,))))

    def test_map_requires_string_keys_and_matching_value_type(self):
        source = Type("Map", (STRING, INT))
        self.assertTrue(is_assignable(source, Type("Map", (STRING, INT))))
        self.assertFalse(is_assignable(source, Type("Map", (STRING, NUMBER))))
        self.assertFalse(is_assignable(Type("Map", (INT, INT)), source))

    def test_common_type_widens_mixed_numbers(self):
        self.assertEqual(common_type((INT, FLOAT)), NUMBER)

    def test_common_type_preserves_matching_generic_types(self):
        array_type = Type("Array", (STRING,))
        self.assertEqual(common_type((array_type, array_type)), array_type)

    def test_common_type_returns_unknown_for_incompatible_types(self):
        self.assertEqual(common_type((INT, STRING)), UNKNOWN)


if __name__ == "__main__":
    unittest.main()