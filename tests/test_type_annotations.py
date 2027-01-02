import unittest

from thangix.lexer import Lexer
from thangix.parser import Function, Let, Located, Parser, TypeAnnotation


def parse(source):
    return Parser(Lexer(source).tokenize()).parse()


class TypeAnnotationParserTests(unittest.TestCase):
    def test_typed_variable_declaration(self):
        node = parse("let count: Int = 3").statements[0].statement
        self.assertIsInstance(node, Let)
        self.assertEqual(node.name, "count")
        self.assertEqual(node.type_annotation, TypeAnnotation("Int"))

    def test_nested_generic_variable_annotation(self):
        node = parse("let values: Array[Map[String, Int]] = []").statements[0].statement
        self.assertEqual(
            node.type_annotation,
            TypeAnnotation("Array", (TypeAnnotation("Map", (
                TypeAnnotation("String"), TypeAnnotation("Int")
            )),)),
        )

    def test_typed_function_parameters_and_return(self):
        node = parse("fn add(left: Int, right: Float): Number { return left + right }").statements[0].statement
        self.assertIsInstance(node, Function)
        self.assertEqual(node.parameters, ["left", "right"])
        self.assertEqual(node.parameter_types, {
            "left": TypeAnnotation("Int"),
            "right": TypeAnnotation("Float"),
        })
        self.assertEqual(node.return_type, TypeAnnotation("Number"))

    def test_untyped_parameters_remain_supported(self):
        node = parse("fn add(left, right) { return left + right }").statements[0].statement
        self.assertEqual(node.parameters, ["left", "right"])
        self.assertEqual(node.parameter_types, {})
        self.assertIsNone(node.return_type)

    def test_mixed_typed_and_untyped_parameters(self):
        node = parse("fn convert(value: String, fallback) { return value }").statements[0].statement
        self.assertEqual(node.parameter_types, {"value": TypeAnnotation("String")})

    def test_typed_declaration_keeps_runtime_compatible_ast_defaults(self):
        node = parse("let value = 5").statements[0].statement
        self.assertIsNone(node.type_annotation)

    def test_struct_method_type_annotations(self):
        node = parse("struct Box { fn set(value: Int): Null { return null } }").statements[0].statement
        method = node.methods[0]
        self.assertEqual(method.parameter_types, {"value": TypeAnnotation("Int")})
        self.assertEqual(method.return_type, TypeAnnotation("Null"))


if __name__ == "__main__":
    unittest.main()
