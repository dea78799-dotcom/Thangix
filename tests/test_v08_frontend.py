import unittest

from thangix.v08.lexer import Lexer, LexerError
from thangix.v08.parser import Parser, ParseError
from thangix.v08 import ast


class ThangixV08LexerTests(unittest.TestCase):
    def test_multi_character_operators(self):
        kinds = [token.kind for token in Lexer(":= -> :: == != <= >=").tokenize()]
        self.assertEqual(kinds[:-1], [":=", "->", "::", "==", "!=", "<=", ">="])

    def test_keywords_and_identifiers(self):
        kinds = [token.kind for token in Lexer("module alpha var value: i32").tokenize()]
        self.assertEqual(kinds[:-1], ["module", "IDENT", "var", "IDENT", ":", "i32"])

    def test_string_escapes(self):
        token = Lexer('"line\\nnext"').tokenize()[0]
        self.assertEqual(token.value, "line\nnext")

    def test_unexpected_character(self):
        with self.assertRaises(LexerError):
            Lexer("@").tokenize()


class ThangixV08ParserTests(unittest.TestCase):
    def parse(self, source):
        return Parser.from_source(source).parse()

    def test_module_and_import(self):
        program = self.parse(
            'module app.main;\n'
            'use "math.thx"::{ add, clamp };\n'
            'entry fn main() -> void { output(add(2, 3)); }'
        )
        self.assertEqual(program.module_name, "app.main")
        self.assertEqual(program.imports[0].names, ["add", "clamp"])
        self.assertTrue(program.declarations[0].entry)

    def test_typed_function_and_record(self):
        program = self.parse(
            'module sample;\n'
            'export record Person { name: text; age: i32; }\n'
            'export fn sum(a: i32, b: i32) -> i32 { return a + b; }'
        )
        self.assertIsInstance(program.declarations[0], ast.RecordDecl)
        function = program.declarations[1]
        self.assertEqual(function.parameters[0].type_ref.name, "i32")
        self.assertEqual(function.return_type.name, "i32")

    def test_typed_variables_and_control_flow(self):
        program = self.parse(
            'module app.main;\n'
            'entry fn main() -> void {\n'
            ' var score: i32 := 7;\n'
            ' if score >= 5 { output(score); } else { output(0); }\n'
            ' for index: i32 in range(0, 3) { output(index); }\n'
            '}'
        )
        body = program.declarations[0].body
        self.assertIsInstance(body.statements[0], ast.VarDecl)
        self.assertIsInstance(body.statements[1], ast.IfStmt)
        self.assertIsInstance(body.statements[2], ast.ForStmt)

    def test_missing_semicolon_is_rejected(self):
        with self.assertRaises(ParseError):
            self.parse('module bad; entry fn main() -> void { var x: i32 := 1 }')

    def test_duplicate_import_name_is_rejected(self):
        with self.assertRaises(ParseError):
            self.parse('module app; use "m.thx"::{ item, item };')


if __name__ == "__main__":
    unittest.main()
