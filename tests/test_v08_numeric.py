import tempfile
import unittest
from pathlib import Path

from thangix.v08.module_loader import ModuleLoader
from thangix.v08.module_runtime import ModuleRuntime, ModuleRuntimeError
from thangix.v08.parser import Parser
from thangix.v08.typechecker import TypeChecker, TypeCheckError


class ThangixV08NumericTests(unittest.TestCase):
    def check(self, source):
        return TypeChecker().check(Parser.from_source(source).parse())

    def run_source(self, body):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "main.thx").write_text(
                "module app; entry fn main() -> void { " + body + " }",
                encoding="utf-8",
            )
            graph = ModuleLoader(directory).load("main.thx")
            output = []
            ModuleRuntime(graph, output=output.append).run()
            return output

    def test_checker_accepts_explicit_numeric_conversions(self):
        self.check(
            "module app; entry fn main() -> void { "
            "var wide: i64 := i64(12); var precise: f32 := f32(2.5); }"
        )

    def test_checker_rejects_non_numeric_conversion(self):
        with self.assertRaisesRegex(TypeCheckError, "requires a numeric argument"):
            self.check('module app; entry fn main() -> void { var n: i64 := i64("12"); }')

    def test_integer_conversion_and_arithmetic(self):
        self.assertEqual(
            self.run_source("var n: i64 := i64(40); output(n + i64(2));"),
            ["42"],
        )

    def test_integer_division_truncates_toward_zero(self):
        self.assertEqual(
            self.run_source("output(i32(-7) / i32(3)); output(i32(-7) % i32(3));"),
            ["-2", "-1"],
        )

    def test_i32_overflow_is_rejected_at_runtime(self):
        with self.assertRaisesRegex(ModuleRuntimeError, "i32 overflow"):
            self.run_source("output(i32(2147483647) + i32(1));")

    def test_f32_rounds_to_binary32_precision(self):
        self.assertEqual(
            self.run_source("output(f32(16777217));"),
            ["16777216.0"],
        )

    def test_f32_overflow_is_rejected(self):
        with self.assertRaisesRegex(ModuleRuntimeError, "f32 overflow"):
            self.run_source("output(f32(350000000000000000000000000000000000000.0));")

    def test_float_division_by_zero_is_rejected(self):
        with self.assertRaisesRegex(ModuleRuntimeError, "Division by zero"):
            self.run_source("output(f64(1.0) / f64(0.0));")

    def test_minimum_i32_literal_is_representable(self):
        self.assertEqual(self.run_source("output(-2147483648);"), ["-2147483648"])

    def test_i64_overflow_is_rejected(self):
        with self.assertRaisesRegex(ModuleRuntimeError, "i64 overflow"):
            self.run_source(
                "var square: i64 := i64(2147483647) * i64(2147483647); "
                "output(square + square + i64(2147483647) * i64(5));"
            )


if __name__ == "__main__":
    unittest.main()
