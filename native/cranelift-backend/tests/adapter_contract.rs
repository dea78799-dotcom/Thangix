use std::fs;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

use thangix_cranelift_backend::{emit_object, BackendError, ENTRY_SYMBOL};
use thangix_core::ir::{
    BasicBlock, BlockId, Function, FunctionId, Instruction, InstructionKind, Module, Terminator,
    ValueId, ValueType,
};
use thangix_core::vm::{self, Value};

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

fn run_native_entry(object: &[u8], optimization: &str) -> (i32, i64, i32, i64) {
    let directory = TestDirectory::new();
    let object_path = directory.0.join("generated.o");
    let runner_path = directory.0.join("runner.c");
    let executable_path = directory.0.join("runner");

    fs::write(&object_path, object).expect("write generated object");
    let runner = format!(
        "#include <stdint.h>\n#include <stdio.h>\n\
         extern int32_t {ENTRY_SYMBOL}(int64_t *);\n\
         int main(void) {{\n\
         int64_t output = INT64_C(-1234567890123456789);\n\
         int32_t success = {ENTRY_SYMBOL}(&output);\n\
         int32_t null_status = {ENTRY_SYMBOL}(NULL);\n\
         printf(\"%d %lld %d %lld\\n\", success, (long long)output, null_status, (long long)output);\n\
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
    let values = stdout
        .split_whitespace()
        .map(|field| field.parse::<i64>().expect("runner field is an integer"))
        .collect::<Vec<_>>();
    assert_eq!(values.len(), 4, "runner emits exactly four fields");
    (values[0] as i32, values[1], values[2] as i32, values[3])
}

#[test]
fn emits_verified_core_ir_as_x86_64_elf() {
    let artifact = emit_object(&answer_module(), "x86_64-unknown-linux-gnu")
        .expect("verified core IR should emit an x86-64 object");
    assert_eq!(artifact.target_triple(), "x86_64-unknown-linux-gnu");
    assert_eq!(&artifact.bytes()[0..4], b"\x7fELF");
    assert_eq!(u16::from_le_bytes([artifact.bytes()[18], artifact.bytes()[19]]), 62);
}

#[test]
fn rejects_invalid_core_ir_before_backend_lowering() {
    let error = emit_object(&Module { functions: Vec::new() }, "x86_64-unknown-linux-gnu")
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
    assert_eq!(u16::from_le_bytes([artifact.bytes()[18], artifact.bytes()[19]]), 183);
}

#[cfg(any(target_arch = "x86_64", target_arch = "aarch64"))]
#[test]
fn emitted_native_entry_matches_vm_and_preserves_output_on_errors_at_o0_and_o2() {
    const SENTINEL: i64 = -1_234_567_890_123_456_789;
    let target = if cfg!(target_arch = "aarch64") {
        "aarch64-unknown-linux-gnu"
    } else {
        "x86_64-unknown-linux-gnu"
    };

    let success = answer_module();
    let vm_success = vm::execute_module(
        &success,
        FunctionId(0),
        &[],
        vm::DEFAULT_MAX_STEPS,
    )
    .expect("core VM executes the same verified IR");
    assert_eq!(vm_success.value, Some(Value::Int(42)));

    let overflow = overflow_module();
    assert_eq!(
        vm::execute_module(&overflow, FunctionId(0), &[], vm::DEFAULT_MAX_STEPS),
        Err(vm::VmError::ArithmeticOverflow),
        "core VM reports checked integer overflow"
    );

    for (module, expected_native) in [
        (&success, (0, 42, 14, 42)),
        (&overflow, (13, SENTINEL, 14, SENTINEL)),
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
