use thangix_cranelift_backend::{emit_object, BackendError};
use thangix_core::ir::{
    BasicBlock, Function, Instruction, InstructionKind, Module, Terminator, ValueId, ValueType,
};

fn answer_module() -> Module {
    Module {
        functions: vec![Function {
            params: Vec::new(),
            entry: thangix_core::ir::BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![BasicBlock {
                id: thangix_core::ir::BlockId(0),
                params: Vec::new(),
                instructions: vec![Instruction {
                    result: ValueId(0),
                    kind: InstructionKind::ConstI64(42),
                }],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(0)),
                }),
            }],
        }],
    }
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
