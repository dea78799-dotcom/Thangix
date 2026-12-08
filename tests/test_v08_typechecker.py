import unittest

from thangix.v08.parser import Parser
from thangix.v08.typechecker import TypeChecker, TypeCheckError


class ThangixV08TypeCheckerTests(unittest.TestCase):
    def check(self, source):
        return TypeChecker().check(Parser.from_source(source).parse())

    def test_valid_typed_program(self):
        self.check(
            'module app.main;\n'
            'fn add(a: i32, b: i32) -> i32 { return a + b; }\n'
            'entry fn main() -> void {\n'
            ' const answer: i32 := add(20, 22);\n'
            ' if answer == 42 { output("ok"); }\n'
            '}'
        )

    def test_rejects_incompatible_initializer(self):
        with self.assertRaisesRegex(TypeCheckError, "expected i32, got text"):
            self.check('module app; entry fn main() -> void { var age: i32 := "twelve"; }')

    def test_rejects_wrong_function_argument(self):
        with self.assertRaisesRegex(TypeCheckError, "expected i32, got bool"):
            self.check(
                'module app; fn square(n: i32) -> i32 { return n * n; } '
                'entry fn main() -> void { square(true); }'
            )

    def test_rejects_wrong_return_type(self):
        with self.assertRaisesRegex(TypeCheckError, "Return value: expected i32, got text"):
            self.check('module app; fn answer() -> i32 { return "42"; }')

    def test_rejects_missing_return(self):
        with self.assertRaisesRegex(TypeCheckError, "may finish without returning"):
            self.check('module app; fn answer(flag: bool) -> i32 { if flag { return 1; } }')

    def test_accepts_return_from_both_if_branches(self):
        self.check(
            'module app; fn choose(flag: bool) -> i32 { '
            'if flag { return 1; } else { return 2; } }'
        )

    def test_rejects_non_boolean_condition(self):
        with self.assertRaisesRegex(TypeCheckError, "If condition: expected bool, got i32"):
            self.check('module app; entry fn main() -> void { if 1 { output(1); } }')

    def test_allows_shadowing_in_nested_block(self):
        self.check(
            'module app; entry fn main() -> void { '
            'var value: i32 := 1; if true { var value: i32 := 2; output(value); } '
            'output(value); }'
        )

    def test_rejects_duplicate_in_same_block(self):
        with self.assertRaisesRegex(TypeCheckError, "already declared in this scope"):
            self.check(
                'module app; entry fn main() -> void { '
                'var value: i32 := 1; var value: i32 := 2; }'
            )

    def test_rejects_constant_assignment(self):
        with self.assertRaisesRegex(TypeCheckError, "Cannot assign to constant"):
            self.check('module app; entry fn main() -> void { const count: i32 := 1; count := 2; }')

    def test_rejects_unknown_name(self):
        with self.assertRaisesRegex(TypeCheckError, "Unknown name 'missing'"):
            self.check('module app; entry fn main() -> void { output(missing); }')

    def test_checks_record_fields(self):
        self.check(
            'module app; record Person { age: i32; } '
            'fn read(person: Person) -> i32 { return person.age; }'
        )
        with self.assertRaisesRegex(TypeCheckError, "has no field 'height'"):
            self.check(
                'module app; record Person { age: i32; } '
                'fn read(person: Person) -> i32 { return person.height; }'
            )

    def test_checks_range_loop_types(self):
        self.check('module app; entry fn main() -> void { for i: i32 in range(0, 3) { output(i); } }')
        with self.assertRaisesRegex(TypeCheckError, "For-loop variable: expected text, got i32"):
            self.check('module app; entry fn main() -> void { for i: text in range(3) { output(i); } }')

    def test_rejects_break_outside_loop(self):
        with self.assertRaisesRegex(TypeCheckError, "inside a loop"):
            self.check('module app; entry fn main() -> void { break; }')

    def test_entry_signature(self):
        with self.assertRaisesRegex(TypeCheckError, "entry function must have no parameters"):
            self.check('module app; entry fn main(value: i32) -> void { }')


if __name__ == "__main__":
    unittest.main()
