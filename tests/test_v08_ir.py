import tempfile
import unittest
from pathlib import Path

from thangix.v08.ir import IR_VERSION, IRFunction, IRRecord, lower_module_graph
from thangix.v08.module_loader import ModuleLoader


class ThangixV08IRTests(unittest.TestCase):
    def test_ir_version_is_explicit(self):
        self.assertEqual(IR_VERSION, "0.1.0")

    def lower(self, source):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "main.thx").write_text(source, encoding="utf-8")
            graph = ModuleLoader(directory).load("main.thx")
            return lower_module_graph(graph)

    def test_lowers_typed_functions_and_expressions(self):
        project = self.lower(
            "module app; "
            "fn add(a: i32, b: i32) -> i32 { "
            "var total: i32 := a + b; return total; } "
            "entry fn main() -> void { output(add(i32(4), i32(5))); }"
        )
        module = project.modules[0]
        add = next(item for item in module.declarations if isinstance(item, IRFunction) and item.name == "add")
        declaration = add.body.statements[0]
        self.assertEqual(declaration.opcode, "declare")
        binary = declaration.operands[0]
        self.assertEqual((binary.opcode, binary.type_name, binary.operator), ("binary", "i32", "+"))
        main = next(item for item in module.declarations if isinstance(item, IRFunction) and item.name == "main")
        output = main.body.statements[0].operands[0]
        self.assertEqual((output.opcode, output.type_name), ("builtin", "void"))
        call = output.operands[0]
        self.assertEqual((call.opcode, call.type_name, call.name), ("call", "i32", "add"))
        self.assertEqual(call.operands[0].opcode, "cast")

    def test_lowers_control_flow_and_record_construction(self):
        project = self.lower(
            "module app; record Point { x: i32; } "
            "entry fn main() -> void { "
            "var p: Point := Point(); "
            "if true { p.x := 3; } else { output(0); } "
            "while false { break; } "
            "for i: i32 in range(2) { output(i); } }"
        )
        declarations = project.modules[0].declarations
        self.assertTrue(any(isinstance(item, IRRecord) and item.name == "Point" for item in declarations))
        main = next(item for item in declarations if isinstance(item, IRFunction))
        self.assertEqual(main.body.statements[0].operands[0].opcode, "record_construct")
        self.assertEqual(main.body.statements[1].opcode, "if")
        self.assertEqual(main.body.statements[2].opcode, "while")
        self.assertEqual(main.body.statements[3].opcode, "for")

    def test_lowers_imported_module_graph_in_dependency_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "math.thx").write_text(
                "module math; export fn twice(value: i32) -> i32 { return value * 2; }",
                encoding="utf-8",
            )
            (root / "main.thx").write_text(
                'module app; use "math.thx"::{ twice }; '
                "entry fn main() -> void { output(twice(21)); }",
                encoding="utf-8",
            )
            graph = ModuleLoader(root).load("main.thx")
            project = lower_module_graph(graph)
        self.assertEqual(project.entry_module, "app")
        self.assertEqual([module.module_name for module in project.modules], ["math", "app"])
        self.assertEqual(project.modules[1].imports[0].names, ("twice",))
        self.assertEqual(project.modules[1].imports[0].module_name, "math")

    def test_lowers_assignment_to_local_variable(self):
        project = self.lower(
            "module app; entry fn main() -> void { "
            "var count: i32 := 1; count := count + 1; }"
        )
        assignment = project.modules[0].declarations[0].body.statements[1]
        self.assertEqual(assignment.opcode, "assign")
        self.assertEqual(assignment.operands[0].opcode, "name")
        self.assertEqual(assignment.operands[0].type_name, "i32")

    def test_shadowed_variables_receive_distinct_binding_identities(self):
        project = self.lower(
            "module app; entry fn main() -> void { "
            "var value: i32 := 1; "
            "if true { var value: i32 := 2; output(value); } "
            "output(value); }"
        )
        main = next(item for item in project.modules[0].declarations
                    if isinstance(item, IRFunction) and item.name == "main")
        outer_decl = main.body.statements[0]
        inner_decl = main.body.statements[1].operands[1].statements[0]
        inner_read = main.body.statements[1].operands[1].statements[1].operands[0].operands[0]
        outer_read = main.body.statements[2].operands[0].operands[0]
        self.assertNotEqual(outer_decl.name, inner_decl.name)
        self.assertEqual(inner_read.name, inner_decl.name)
        self.assertEqual(outer_read.name, outer_decl.name)

    def test_type_errors_prevent_ir_lowering(self):
        with self.assertRaises(Exception):
            self.lower('module app; entry fn main() -> void { var n: i32 := "wrong"; }')


if __name__ == "__main__":
    unittest.main()
