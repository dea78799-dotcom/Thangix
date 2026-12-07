import tempfile
import unittest
from pathlib import Path

from thangix.v08.cfg import (
    BasicBlock,
    CFGFunction,
    CFG_VERSION,
    ControlFlowGraph,
    CFGValidationError,
    CFGTerminator,
    lower_project,
    validate_function,
)
from thangix.v08.ir import IRExpression, lower_module_graph
from thangix.v08.module_loader import ModuleLoader


class ThangixV08CFGTests(unittest.TestCase):
    def test_cfg_version_is_explicit(self):
        self.assertEqual(CFG_VERSION, "0.1.0")

    def lower(self, source):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "main.thx").write_text(source, encoding="utf-8")
            graph = ModuleLoader(directory).load("main.thx")
            return lower_project(lower_module_graph(graph))

    def function(self, project, name="main"):
        module = project.modules[0]
        return next(item for item in module.declarations
                    if isinstance(item, CFGFunction) and item.name == name)

    def test_if_else_becomes_branch_and_merge_blocks(self):
        project = self.lower(
            "module app; entry fn main() -> void { "
            "if true { output(1); } else { output(2); } output(3); }"
        )
        cfg = self.function(project).cfg
        blocks = {block.block_id: block for block in cfg.blocks}
        branch = blocks[cfg.entry_block].terminator
        self.assertEqual(branch.opcode, "branch")
        self.assertEqual(len(branch.targets), 2)
        then_block, else_block = (blocks[item] for item in branch.targets)
        self.assertEqual(then_block.terminator.opcode, "jump")
        self.assertEqual(else_block.terminator.opcode, "jump")
        self.assertEqual(then_block.terminator.targets, else_block.terminator.targets)
        merge = blocks[then_block.terminator.targets[0]]
        self.assertEqual(merge.instructions[0].opcode, "evaluate")
        self.assertEqual(merge.terminator.opcode, "return")

    def test_if_without_else_branches_to_merge_block(self):
        project = self.lower(
            "module app; entry fn main() -> void { "
            "if true { output(1); } output(2); }"
        )
        cfg = self.function(project).cfg
        blocks = {block.block_id: block for block in cfg.blocks}
        branch = blocks[cfg.entry_block].terminator
        then_block = blocks[branch.targets[0]]
        merge_block = blocks[branch.targets[1]]
        self.assertEqual(branch.opcode, "branch")
        self.assertEqual(then_block.terminator.targets, (merge_block.block_id,))
        self.assertEqual(merge_block.instructions[0].operands[0].operands[0].name, "output")

    def test_while_loop_routes_break_and_continue_correctly(self):
        project = self.lower(
            "module app; entry fn main() -> void { "
            "while true { if false { break; } continue; } }"
        )
        cfg = self.function(project).cfg
        blocks = {block.block_id: block for block in cfg.blocks}
        header = blocks[cfg.entry_block].terminator.targets[0]
        branch = blocks[header].terminator
        body_id, exit_id = branch.targets
        body_blocks = [block for block in cfg.blocks if block.block_id not in {cfg.entry_block, header, exit_id}]
        self.assertTrue(any(
            block.block_id != cfg.entry_block
            and block.terminator.opcode == "jump"
            and block.terminator.targets == (header,)
            for block in body_blocks
        ))
        self.assertTrue(any(
            block.terminator.opcode == "jump"
            and block.terminator.targets == (exit_id,)
            for block in body_blocks
        ))
        self.assertTrue(any(block.block_id == body_id for block in cfg.blocks))
        validate_function(self.function(project))

    def test_for_loop_has_iterator_header_and_exit(self):
        project = self.lower(
            "module app; entry fn main() -> void { "
            "for item: i32 in range(3) { output(item); } }"
        )
        cfg = self.function(project).cfg
        instructions = [item for block in cfg.blocks for item in block.instructions]
        terminators = [block.terminator for block in cfg.blocks]
        self.assertTrue(any(item.opcode == "for_iter_init" for item in instructions))
        iterator = next(item for item in terminators if item.opcode == "for_iter_next")
        self.assertEqual(len(iterator.targets), 2)
        self.assertTrue(any(item.opcode == "return" for item in terminators))

    def test_return_in_both_if_branches_leaves_no_fallthrough(self):
        project = self.lower(
            "module app; fn choose(flag: bool) -> i32 { "
            "if flag { return 1; } else { return 2; } }"
        )
        function = self.function(project, "choose")
        self.assertTrue(all(block.terminator is not None for block in function.cfg.blocks))
        self.assertEqual(
            sum(block.terminator.opcode == "return" for block in function.cfg.blocks), 2
        )
        self.assertEqual(
            sum(block.terminator.opcode == "unreachable" for block in function.cfg.blocks), 1
        )
        validate_function(function)

    def test_validator_rejects_unknown_branch_target(self):
        function = CFGFunction(
            "bad", (), "void",
            ControlFlowGraph(0, (
                BasicBlock(0, (), CFGTerminator("jump", targets=(99,))),
            )),
        )
        with self.assertRaisesRegex(CFGValidationError, "missing block"):
            validate_function(function)

    def test_validator_rejects_block_without_terminator(self):
        function = CFGFunction(
            "bad", (), "void",
            ControlFlowGraph(0, (BasicBlock(0, (), None),)),
        )
        with self.assertRaisesRegex(CFGValidationError, "no terminator"):
            validate_function(function)

    def test_validator_rejects_return_type_mismatch(self):
        function = CFGFunction(
            "bad", (), "i32",
            ControlFlowGraph(0, (
                BasicBlock(0, (), CFGTerminator(
                    "return", (IRExpression("constant", "text", value="wrong"),)
                )),
            )),
        )
        with self.assertRaisesRegex(CFGValidationError, "must return i32"):
            validate_function(function)


if __name__ == "__main__":
    unittest.main()
