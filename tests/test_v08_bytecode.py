import tempfile
import unittest
from pathlib import Path

from thangix.v08.bytecode import (
    BCBlock, BCFunction, BCInstruction, BCTerminator, BytecodeError,
    BYTECODE_VERSION, compile_project, verify_function,
)
from thangix.v08.module_loader import ModuleLoader
from thangix.v08.vm import BytecodeRuntimeError, BytecodeVM


class ThangixV08BytecodeTests(unittest.TestCase):
    def compile(self, source, extra=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            if extra:
                for name, content in extra.items():
                    (root / name).write_text(content, encoding="utf-8")
            (root / "main.thx").write_text(source, encoding="utf-8")
            graph = ModuleLoader(root).load("main.thx")
            return compile_project(graph)

    def execute(self, source, extra=None):
        program = self.compile(source, extra)
        output = []
        BytecodeVM(program, output=output.append).run()
        return output, program

    def test_version_and_register_allocation(self):
        output, program = self.execute(
            "module app; entry fn main() -> void { var n: i32 := 2 + 3; output(n); }"
        )
        self.assertEqual(BYTECODE_VERSION, "0.1.0")
        self.assertEqual(output, ["5"])
        entry = next(item for item in program.modules[-1].declarations
                     if hasattr(item, "register_names"))
        self.assertEqual(len(entry.register_names), len(set(entry.register_names)))

    def test_if_else_and_loop_execution(self):
        output, _ = self.execute(
            "module app; entry fn main() -> void { "
            "var total: i32 := 0; "
            "for i: i32 in range(1, 5) { total := total + i; } "
            "if total == 10 { output(total); } else { output(0); } }"
        )
        self.assertEqual(output, ["10"])

    def test_nested_shadowed_variables_keep_separate_values(self):
        output, _ = self.execute(
            "module app; entry fn main() -> void { "
            "var value: i32 := 1; "
            "if true { var value: i32 := 2; output(value); } "
            "output(value); }"
        )
        self.assertEqual(output, ["2", "1"])

    def test_function_calls_and_recursion(self):
        output, _ = self.execute(
            "module app; fn factorial(n: i32) -> i32 { "
            "if n <= 1 { return 1; } else { return n * factorial(n - 1); } } "
            "entry fn main() -> void { output(factorial(5)); }"
        )
        self.assertEqual(output, ["120"])

    def test_numeric_casts_and_overflow(self):
        output, _ = self.execute(
            "module app; entry fn main() -> void { output(f32(1.25) + f32(2.5)); }"
        )
        self.assertEqual(output, ["3.75"])
        program = self.compile(
            "module app; entry fn main() -> void { "
            "var x: i32 := 2147483647; output(x + 1); }"
        )
        with self.assertRaisesRegex(BytecodeRuntimeError, "overflow"):
            BytecodeVM(program).run()

    def test_record_fields_and_array_indexing(self):
        output, _ = self.execute(
            "module app; record Counter { value: i32; } "
            "entry fn main() -> void { var c: Counter := Counter(); "
            "c.value := 9; output(c.value); output([1, 2][1]); }"
        )
        self.assertEqual(output, ["9", "2"])

    def test_imported_function(self):
        output, _ = self.execute(
            'module app; use "math.thx"::{ twice }; '
            "entry fn main() -> void { output(twice(8)); }",
            {"math.thx": "module math; export fn twice(n: i32) -> i32 { return n * 2; }"},
        )
        self.assertEqual(output, ["16"])

    def test_imported_symbols_resolve_to_their_exact_source_modules(self):
        extra = {
            "a.thx": "module a; export fn value() -> i32 { return 3; }",
            "b.thx": "module b; export fn value() -> i32 { return 4; }",
            "left.thx": 'module left; use "a.thx"::{ value }; export fn left_value() -> i32 { return value(); }',
            "right.thx": 'module right; use "b.thx"::{ value }; export fn right_value() -> i32 { return value(); }',
        }
        output, _ = self.execute(
            'module app; use "left.thx"::{ left_value }; '
            'use "right.thx"::{ right_value }; '
            'entry fn main() -> void { output(left_value() + right_value()); }',
            extra,
        )
        self.assertEqual(output, ["7"])

    def test_validator_rejects_bad_register(self):
        function = BCFunction(
            "bad", (), (), "void", 0, ("%0",),
            (BCBlock(0, (BCInstruction("store", 0, (3,), "i32"),),
                     BCTerminator("return")),),
        )
        with self.assertRaises(BytecodeError):
            verify_function(function)

    def test_validator_rejects_missing_block(self):
        function = BCFunction(
            "bad", (), (), "void", 0, (),
            (BCBlock(0, (), BCTerminator("jump", targets=(9,))),),
        )
        with self.assertRaisesRegex(BytecodeError, "missing block"):
            verify_function(function)

    def test_execution_step_limit(self):
        program = self.compile(
            "module app; entry fn main() -> void { while true { } }"
        )
        with self.assertRaisesRegex(BytecodeRuntimeError, "step limit"):
            BytecodeVM(program, max_steps=20).run()

    def test_call_depth_limit(self):
        program = self.compile(
            "module app; fn loop(n: i32) -> i32 { return loop(n + 1); } "
            "entry fn main() -> void { output(loop(0)); }"
        )
        with self.assertRaisesRegex(BytecodeRuntimeError, "call depth"):
            BytecodeVM(program, max_call_depth=8).run()


if __name__ == "__main__":
    unittest.main()
