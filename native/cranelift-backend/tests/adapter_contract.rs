use std::fs;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

use thangix_core::ir::{
    BasicBlock, BlockId, Function, FunctionId, Instruction, InstructionKind, Module, Terminator,
    ValueId, ValueType,
};
use thangix_core::vm::{self, Value};

use thangix_cranelift_backend::{BackendError, ENTRY_SYMBOL, emit_bytecode_object, emit_object};

static NEXT_DIRECTORY_ID: AtomicU64 = AtomicU64::new(0);

fn answer_module() -> Module {
    Module {
        functions: vec![Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![
                    Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstI64(40),
                    },
                    Instruction {
                        result: ValueId(1),
                        kind: InstructionKind::ConstI64(2),
                    },
                    Instruction {
                        result: ValueId(2),
                        kind: InstructionKind::AddChecked {
                            lhs: ValueId(0),
                            rhs: ValueId(1),
                        },
                    },
                ],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(2)),
                }),
            }],
        }],
    }
}

fn thxb_add_program() -> Vec<u8> {
    let mut bytes = Vec::from(*thangix_core::bytecode::MAGIC);
    bytes.extend_from_slice(&thangix_core::bytecode::FORMAT_MAJOR.to_le_bytes());
    bytes.extend_from_slice(&thangix_core::bytecode::FORMAT_MINOR.to_le_bytes());
    bytes.extend_from_slice(&4_u32.to_le_bytes());
    bytes.extend_from_slice(&0_u32.to_le_bytes());
    for (opcode, operand) in [
        (thangix_core::vm::Opcode::ConstInt as u8, 40_i64),
        (thangix_core::vm::Opcode::ConstInt as u8, 2_i64),
        (thangix_core::vm::Opcode::Add as u8, 0_i64),
        (thangix_core::vm::Opcode::Halt as u8, 0_i64),
    ] {
        bytes.push(opcode);
        bytes.extend_from_slice(&operand.to_le_bytes());
    }
    bytes
}

fn thxb_branch_program(condition: bool) -> Vec<u8> {
    let mut bytes = Vec::from(*thangix_core::bytecode::MAGIC);
    bytes.extend_from_slice(&thangix_core::bytecode::FORMAT_MAJOR.to_le_bytes());
    bytes.extend_from_slice(&thangix_core::bytecode::FORMAT_MINOR.to_le_bytes());
    bytes.extend_from_slice(&6_u32.to_le_bytes());
    bytes.extend_from_slice(&0_u32.to_le_bytes());
    for (opcode, operand) in [
        (
            thangix_core::vm::Opcode::ConstBool as u8,
            i64::from(condition),
        ),
        (thangix_core::vm::Opcode::JumpIfFalse as u8, 4_i64),
        (thangix_core::vm::Opcode::ConstInt as u8, 42_i64),
        (thangix_core::vm::Opcode::Jump as u8, 5_i64),
        (thangix_core::vm::Opcode::ConstInt as u8, 0_i64),
        (thangix_core::vm::Opcode::Halt as u8, 0_i64),
    ] {
        bytes.push(opcode);
        bytes.extend_from_slice(&operand.to_le_bytes());
    }
    bytes
}

fn overflow_module() -> Module {
    Module {
        functions: vec![Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![
                    Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstI64(i64::MAX),
                    },
                    Instruction {
                        result: ValueId(1),
                        kind: InstructionKind::ConstI64(1),
                    },
                    Instruction {
                        result: ValueId(2),
                        kind: InstructionKind::AddChecked {
                            lhs: ValueId(0),
                            rhs: ValueId(1),
                        },
                    },
                ],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(2)),
                }),
            }],
        }],
    }
}

struct TestDirectory(std::path::PathBuf);

impl TestDirectory {
    fn new() -> Self {
        let id = NEXT_DIRECTORY_ID.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!(
            "thangix-cranelift-adapter-{}-{id}",
            std::process::id()
        ));
        fs::create_dir(&path).expect("create isolated adapter test directory");
        Self(path)
    }
}

impl Drop for TestDirectory {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn run_native_entry(object: &[u8], optimization: &str) -> (i32, i64, i32, u64, u64) {
    const GUARD_BEFORE: u64 = 0x1122_3344_5566_7788;
    const GUARD_AFTER: u64 = 0x8877_6655_4433_2211;
    let directory = TestDirectory::new();
    let object_path = directory.0.join("generated.o");
    let runner_path = directory.0.join("runner.c");
    let executable_path = directory.0.join("runner");

    fs::write(&object_path, object).expect("write generated object");
    let runner = format!(
        "#include <stddef.h>\n#include <stdint.h>\n#include <stdio.h>\n\
         struct guarded_output {{ uint64_t before; int64_t value; uint64_t after; }};\n\
         _Static_assert(sizeof(int32_t) == 4, \"status width\");\n\
         _Static_assert(sizeof(int64_t) == 8, \"value width\");\n\
         _Static_assert(offsetof(struct guarded_output, value) == 8, \"output offset\");\n\
         _Static_assert(offsetof(struct guarded_output, after) == 16, \"guard offset\");\n\
         extern int32_t {ENTRY_SYMBOL}(int64_t *);\n\
         int main(void) {{\n\
         struct guarded_output output = {{ UINT64_C(0x{GUARD_BEFORE:016x}), INT64_C(-1234567890123456789), UINT64_C(0x{GUARD_AFTER:016x}) }};\n\
         int32_t success = {ENTRY_SYMBOL}(&output.value);\n\
         int32_t null_status = {ENTRY_SYMBOL}(NULL);\n\
         printf(\"%d %lld %d %llu %llu\\n\", success, (long long)output.value, null_status, (unsigned long long)output.before, (unsigned long long)output.after);\n\
         return 0;\n}}\n"
    );
    fs::write(&runner_path, runner).expect("write C ABI runner");

    let compile = Command::new("cc")
        .args(["-std=c11", "-Wall", "-Wextra", "-Werror", optimization])
        .arg(&object_path)
        .arg(&runner_path)
        .arg("-o")
        .arg(&executable_path)
        .output()
        .expect("invoke system C compiler and linker");
    assert!(
        compile.status.success(),
        "native adapter link failed: {}",
        String::from_utf8_lossy(&compile.stderr)
    );

    let execution = Command::new(&executable_path)
        .output()
        .expect("execute emitted native entry");
    assert!(
        execution.status.success(),
        "native entry runner failed: {}",
        String::from_utf8_lossy(&execution.stderr)
    );
    let stdout = String::from_utf8(execution.stdout).expect("runner output is UTF-8");
    let mut fields = stdout.split_whitespace();
    let status = fields
        .next()
        .expect("runner emits status")
        .parse()
        .expect("status is i32");
    let value = fields
        .next()
        .expect("runner emits value")
        .parse()
        .expect("value is i64");
    let null_status = fields
        .next()
        .expect("runner emits null-pointer status")
        .parse()
        .expect("null-pointer status is i32");
    let guard_before = fields
        .next()
        .expect("runner emits leading guard")
        .parse()
        .expect("leading guard is u64");
    let guard_after = fields
        .next()
        .expect("runner emits trailing guard")
        .parse()
        .expect("trailing guard is u64");
    assert!(fields.next().is_none(), "runner emits exactly five fields");
    (status, value, null_status, guard_before, guard_after)
}

#[test]
fn emits_verified_core_ir_as_x86_64_elf() {
    let artifact = emit_object(&answer_module(), "x86_64-unknown-linux-gnu")
        .expect("verified core IR should emit an x86-64 object");
    assert_eq!(artifact.target_triple(), "x86_64-unknown-linux-gnu");
    assert_eq!(&artifact.bytes()[0..4], b"\x7fELF");
    assert_eq!(
        u16::from_le_bytes([artifact.bytes()[18], artifact.bytes()[19]]),
        62
    );
}

#[test]
fn rejects_invalid_core_ir_before_backend_lowering() {
    let error = emit_object(
        &Module {
            functions: Vec::new(),
        },
        "x86_64-unknown-linux-gnu",
    )
    .expect_err("empty modules must be rejected");
    assert!(matches!(error, BackendError::InvalidModule(_)));
}

#[test]
fn rejects_unsupported_target_triples() {
    let error = emit_object(&answer_module(), "wasm32-unknown-unknown")
        .expect_err("unsupported targets must be rejected explicitly");
    assert!(matches!(error, BackendError::UnsupportedTarget(_)));
}

#[test]
fn emits_aarch64_object_from_the_same_core_ir() {
    let artifact = emit_object(&answer_module(), "aarch64-unknown-linux-gnu")
        .expect("verified core IR should cross-compile to AArch64");
    assert_eq!(
        u16::from_le_bytes([artifact.bytes()[18], artifact.bytes()[19]]),
        183
    );
}

#[cfg(any(target_arch = "x86_64", target_arch = "aarch64"))]
#[test]
fn thxb_bytecode_compiles_to_native_object_and_matches_vm() {
    let bytecode = thxb_add_program();
    let decoded =
        thangix_core::bytecode::decode_program(&bytecode).expect("test THXB program decodes");
    let ir = thangix_core::ir_builder::build_ir(&decoded)
        .expect("test THXB program builds verified core IR");
    let module = Module {
        functions: vec![ir],
    };
    let vm_result = vm::execute_module(&module, FunctionId(0), &[], vm::DEFAULT_MAX_STEPS)
        .expect("core VM executes bytecode-derived IR");
    assert_eq!(vm_result.value, Some(Value::Int(42)));

    let target = if cfg!(target_arch = "aarch64") {
        "aarch64-unknown-linux-gnu"
    } else {
        "x86_64-unknown-linux-gnu"
    };
    let artifact = emit_bytecode_object(&bytecode, target)
        .expect("THXB bytecode compiles through IR to a native object");
    for optimization in ["-O0", "-O2"] {
        assert_eq!(
            run_native_entry(artifact.bytes(), optimization),
            (0, 42, 14, 0x1122_3344_5566_7788, 0x8877_6655_4433_2211),
            "compiled bytecode matches VM at {optimization}"
        );
    }
}

#[cfg(any(target_arch = "x86_64", target_arch = "aarch64"))]
#[test]
fn thxb_control_flow_compiles_to_native_and_matches_vm() {
    let target = if cfg!(target_arch = "aarch64") {
        "aarch64-unknown-linux-gnu"
    } else {
        "x86_64-unknown-linux-gnu"
    };
    for (condition, expected) in [(true, 42), (false, 0)] {
        let bytecode = thxb_branch_program(condition);
        let decoded = thangix_core::bytecode::decode_program(&bytecode)
            .expect("branching THXB program decodes");
        let ir = thangix_core::ir_builder::build_ir(&decoded)
            .expect("branching THXB program builds verified CFG IR");
        let module = Module {
            functions: vec![ir],
        };
        let vm_result = vm::execute_module(&module, FunctionId(0), &[], vm::DEFAULT_MAX_STEPS)
            .expect("core VM executes branching IR");
        assert_eq!(vm_result.value, Some(Value::Int(expected)));

        let artifact = emit_bytecode_object(&bytecode, target)
            .expect("branching THXB compiles to native object");
        for optimization in ["-O0", "-O2"] {
            assert_eq!(
                run_native_entry(artifact.bytes(), optimization),
                (
                    0,
                    expected,
                    14,
                    0x1122_3344_5566_7788,
                    0x8877_6655_4433_2211,
                ),
                "native CFG result matches VM for {condition} at {optimization}"
            );
        }
    }
}

#[test]
fn thxb_compilation_distinguishes_valid_but_unsupported_opcodes() {
    let mut bytecode = Vec::from(*thangix_core::bytecode::MAGIC);
    bytecode.extend_from_slice(&thangix_core::bytecode::FORMAT_MAJOR.to_le_bytes());
    bytecode.extend_from_slice(&thangix_core::bytecode::FORMAT_MINOR.to_le_bytes());
    bytecode.extend_from_slice(&4_u32.to_le_bytes());
    bytecode.extend_from_slice(&0_u32.to_le_bytes());
    for (opcode, operand) in [
        (thangix_core::vm::Opcode::ConstInt as u8, 9_i64),
        (thangix_core::vm::Opcode::ConstInt as u8, 3_i64),
        (thangix_core::vm::Opcode::Div as u8, 0_i64),
        (thangix_core::vm::Opcode::Halt as u8, 0_i64),
    ] {
        bytecode.push(opcode);
        bytecode.extend_from_slice(&operand.to_le_bytes());
    }

    let error = emit_bytecode_object(&bytecode, "x86_64-unknown-linux-gnu")
        .expect_err("valid but unsupported bytecode must fail during IR construction");
    assert!(matches!(error, BackendError::BytecodeLowering(_)));
}

#[test]
fn thxb_compilation_rejects_invalid_bytecode_before_codegen() {
    let error = emit_bytecode_object(b"not THXB", "x86_64-unknown-linux-gnu")
        .expect_err("invalid bytecode must not reach code generation");
    assert!(matches!(error, BackendError::BytecodeDecode(_)));
}

#[cfg(any(target_arch = "x86_64", target_arch = "aarch64"))]
#[test]
fn emitted_native_entry_matches_vm_and_preserves_output_on_errors_at_o0_and_o2() {
    const SENTINEL: i64 = -1_234_567_890_123_456_789;
    const GUARD_BEFORE: u64 = 0x1122_3344_5566_7788;
    const GUARD_AFTER: u64 = 0x8877_6655_4433_2211;
    let target = if cfg!(target_arch = "aarch64") {
        "aarch64-unknown-linux-gnu"
    } else {
        "x86_64-unknown-linux-gnu"
    };

    let success = answer_module();
    let vm_success = vm::execute_module(&success, FunctionId(0), &[], vm::DEFAULT_MAX_STEPS)
        .expect("core VM executes the same verified IR");
    assert_eq!(vm_success.value, Some(Value::Int(42)));

    let overflow = overflow_module();
    assert_eq!(
        vm::execute_module(&overflow, FunctionId(0), &[], vm::DEFAULT_MAX_STEPS),
        Err(vm::VmError::ArithmeticOverflow),
        "core VM reports checked integer overflow"
    );

    for (module, expected_native) in [
        (&success, (0, 42, 14, GUARD_BEFORE, GUARD_AFTER)),
        (&overflow, (13, SENTINEL, 14, GUARD_BEFORE, GUARD_AFTER)),
    ] {
        let artifact = emit_object(module, target).expect("emit host-native object");
        for optimization in ["-O0", "-O2"] {
            assert_eq!(
                run_native_entry(artifact.bytes(), optimization),
                expected_native,
                "native result, overflow propagation, and null-output ABI at {optimization}"
            );
        }
    }
}
