import tempfile
import unittest
from pathlib import Path

from thangix.v08.module_loader import ModuleLoader
from thangix.v08.module_runtime import ModuleRuntime, ModuleRuntimeError


class ThangixV08ModuleRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.output = []

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, source):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    def run_program(self, entry="main.thx", max_steps=100000):
        graph = ModuleLoader(self.root).load(entry)
        return ModuleRuntime(graph, output=self.output.append, max_steps=max_steps).run()

    def test_runs_imported_function_in_owning_module_environment(self):
        self.write("math.thx", "module math; const_placeholder")
        self.write("math.thx", "module math; export fn add(a: i32, b: i32) -> i32 { return a + b; }")
        self.write("main.thx", 'module app; use "math.thx"::{ add }; entry fn main() -> void { output(add(20, 22)); }')
        self.run_program()
        self.assertEqual(self.output, ["42"])

    def test_shared_dependency_is_initialized_once_in_diamond_graph(self):
        self.write("shared.thx", "module shared; export fn value() -> i32 { output(7); return 7; }")
        self.write("left.thx", 'module left; use "shared.thx"::{ value }; export fn left_value() -> i32 { return value(); }')
        self.write("right.thx", 'module right; use "shared.thx"::{ value }; export fn right_value() -> i32 { return value(); }')
        self.write("main.thx", 'module app; use "left.thx"::{ left_value }; use "right.thx"::{ right_value }; entry fn main() -> void { output(left_value() + right_value()); }')
        self.run_program()
        self.assertEqual(self.output, ["7", "7", "14"])
        self.assertEqual(len(ModuleLoader(self.root).load("main.thx").modules), 4)

    def test_private_declaration_is_not_visible_to_importer(self):
        self.write("lib.thx", "module lib; fn secret() -> i32 { return 9; } export fn visible() -> i32 { return secret(); }")
        self.write("main.thx", 'module app; use "lib.thx"::{ visible }; entry fn main() -> void { output(secret()); }')
        with self.assertRaisesRegex(Exception, "Unknown name 'secret'"):
            self.run_program()

    def test_record_values_and_field_assignment(self):
        self.write("types.thx", "module types; export record Person { age: i32; }")
        self.write("main.thx", 'module app; use "types.thx"::{ Person }; entry fn main() -> void { var p: Person := Person(); p.age := 12; output(p.age); }')
        self.run_program()
        self.assertEqual(self.output, ["12"])

    def test_range_for_and_control_flow(self):
        self.write("main.thx", "module app; entry fn main() -> void { var total: i32 := 0; for i: i32 in range(1, 5) { if i == 3 { continue; } total := total + i; } output(total); }")
        self.run_program()
        self.assertEqual(self.output, ["7"])

    def test_runtime_errors_include_source_module(self):
        self.write("bad.thx", "module bad; export fn fail() -> i32 { return 1 / 0; }")
        self.write("main.thx", 'module app; use "bad.thx"::{ fail }; entry fn main() -> void { output(fail()); }')
        with self.assertRaisesRegex(ModuleRuntimeError, "bad.thx: Division by zero"):
            self.run_program()

    def test_step_limit_is_shared_across_modules_and_calls(self):
        self.write("lib.thx", "module lib; export fn work() -> i32 { var n: i32 := 0; while n < 10 { n := n + 1; } return n; }")
        self.write("main.thx", 'module app; use "lib.thx"::{ work }; entry fn main() -> void { output(work()); }')
        with self.assertRaisesRegex(ModuleRuntimeError, "Execution step limit exceeded"):
            self.run_program(max_steps=8)

    def test_missing_entry_is_rejected(self):
        self.write("main.thx", "module app; fn helper() -> void {}")
        with self.assertRaisesRegex(ModuleRuntimeError, "exactly one entry"):
            self.run_program()


if __name__ == "__main__":
    unittest.main()
