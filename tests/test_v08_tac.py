import tempfile
import unittest
from pathlib import Path

from thangix.v08.cfg import lower_project
from thangix.v08.ir import lower_module_graph
from thangix.v08.module_loader import ModuleLoader
from thangix.v08.tac import (
    TACBlock,
    TACFunction,\n    TACInstruction,
    TACTerminator,
    TACValidationError,
    TAC_VERSION,
    lower_cfg_project,
    validate_function,
)


class ThangixV08TACTests(unittest.TestCase):
    def lower(self, source):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "main.thx").write_text(source, encoding="utf-8")
            graph = ModuleLoader(directory).load("main.thx")
            typed_ir = lower_module_graph(graph)
            cfg = lower_project(typed_ir)
            return lower_cfg_project(cfg)

    def function(self, project, name="main"):
        module = project.modules[-1]
        return next(item for item in module.declarations
                    if isinstance(item, TACFunction) and item.name == name)

    def test_tac_version_is_explicit(self):
        self.assertEqual(TAC_VERSION, "0.1.0")

    def test_binary_expression_is_lowered_to_three_address_operations(self):
        project = self.lower(
            "module app; entry fn main() -> void { "
            "var result: i32 := (2 + 3) * 4; output(result); }"
        )
        function = self.function(project)
        instructions = [item for block in function.blocks for item in block.instructions]
        binary = [item for item in instructions if item.opcode == "binary"]
        self.assertEqual(len(binary), 2)
        self.assertTrue(all(item.destination is not None for item in binary))
        self.assertTrue(all(len(item.operands) == 2 for item in binary))
        self.assertTrue(all(isinstance(value, str) for item in binary for value in item.operands))
        self.assertTrue(all(item.type_name == "i32" for item in binary))
        self.assertTrue(all(block.terminator is not None for block in function.blocks))
        validate_function(function)

    def test_nested_calls_and_casts_are_evaluated_left_to_right(self):
        project = self.lower(
            "module app; fn add(a: i32, b: i32) -> i32 { return a + b; } "
            "entry fn main() -> void { output(add(i32(4), i32(5))); }"
        )
        function = self.function(project)
        instructions = [item for block in function.blocks for item in block.instructions]
        opcodes = [item.opcode for item in instructions]
        self.assertLess(opcodes.index("cast"), opcodes.index("call"))
        call = next(item for item in instructions if item.opcode == "call")
        self.assertEqual(call.name, "add")
        self.assertEqual(len(call.operands), 2)
        self.assertTrue(all(value.startswith("%") for value in call.operands))

    def test_branch_condition_is_materialized_before_terminator(self):
        project = self.lower(
            "module app; entry fn main() -> void { "
            "if (1 + 2) == 3 { output(1); } else { output(0); } }"
        )
        function = self.function(project)
        branch_block = next(block for block in function.blocks
                            if block.terminator.opcode == "branch")
        self.assertTrue(any(item.opcode == "binary" for item in branch_block.instructions))
        self.assertEqual(len(branch_block.terminator.operands), 1)
        self.assertTrue(branch_block.terminator.operands[0].startswith("%"))

    def test_record_field_assignment_uses_explicit_store(self):
        project = self.lower(
            "module app; record Counter { value: i32; } "
            "entry fn main() -> void { "
            "var counter: Counter := Counter(); counter.value := 7; "
            "output(counter.value); }"
        )
        function = self.function(project)
        instructions = [item for block in function.blocks for item in block.instructions]
        store = next(item for item in instructions if item.opcode == "store_field")
        self.assertEqual(store.name, "value")
        self.assertEqual(len(store.operands), 2)
        self.assertTrue(all(isinstance(value, str) for value in store.operands))
        self.assertTrue(any(item.opcode == "field_get" for item in instructions))
        validate_function(function)

    def test_return_value_is_lowered_to_temporary_or_variable(self):
        project = self.lower(
            "module app; fn calculate(value: i32) -> i32 { "
            "return value * 2 + 1; } "
            "entry fn main() -> void { output(calculate(5)); }"
        )
        calculate = self.function(project, "calculate")
        return_block = next(block for block in calculate.blocks
                            if block.terminator.opcode == "return")
        self.assertEqual(len(return_block.terminator.operands), 1)
        self.assertTrue(return_block.terminator.operands[0].startswith("%"))
        validate_function(calculate)

    def test_for_loop_has_explicit_iterator_operations(self):
        project = self.lower(
            "module app; entry fn main() -> void { "
            "for item: i32 in range(3) { output(item); } }"
        )
        function = self.function(project)
        instructions = [item for block in function.blocks for item in block.instructions]
        terminators = [block.terminator for block in function.blocks]
        self.assertTrue(any(item.opcode == "iterator_init" for item in instructions))
        self.assertTrue(any(item.opcode == "iterator_branch" for item in terminators))
        iterator_branch = next(item for item in terminators
                               if item.opcode == "iterator_branch")
        self.assertEqual(len(iterator_branch.targets), 2)
        validate_function(function)

    def test_imported_modules_are_lowered_in_dependency_order(self):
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
            project = lower_cfg_project(lower_project(lower_module_graph(graph)))
        self.assertEqual(project.entry_module, "app")
        self.assertEqual([item.module_name for item in project.modules], ["math", "app"])

    def test_validator_rejects_branch_without_condition(self):
        function = TACFunction(
            "invalid", (), "void", 0,
            (
                TACBlock(0, (), TACTerminator("branch", targets=(1, 1))),
                TACBlock(1, (), TACTerminator("return")),
            ),
        )
        with self.assertRaisesRegex(TACValidationError, "requires one operand"):
            validate_function(function)

    def test_validator_rejects_non_boolean_branch_condition(self):
        function = TACFunction(
            "invalid", (), "void", 0,
            (
                TACBlock(0, (), TACTerminator(
                    "branch", ("%0",), (1, 1), type_name="i32"
                )),
                TACBlock(1, (), TACTerminator("return")),
            ),
        )
        with self.assertRaisesRegex(TACValidationError, "bool condition"):
            validate_function(function)

    def test_validator_rejects_missing_branch_target(self):
        function = TACFunction(
            "invalid", (), "void", 0,
            (TACBlock(0, (), TACTerminator("jump", targets=(8,))),),
        )
        with self.assertRaises(TACValidationError):
            validate_function(function)


if __name__ == "__main__":
    unittest.main()
