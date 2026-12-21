//! Cranelift object emission for verified Thangix core IR.
//!
//! The core crate remains dependency-free. This adapter owns all Cranelift
//! dependencies and accepts only the target-independent IR exposed by core.

pub mod ir {
    pub use thangix_core::ir::*;
}

/// Stable exported symbol used to enter a compiled Thangix IR module.
pub const ENTRY_SYMBOL: &str = "thangix_entry";

mod manifest;
pub use manifest::{AbiVersion, ArtifactManifest};

#[path = "lowering.rs"]
mod lowering;

use cranelift_codegen::{isa, settings};
use cranelift_module::default_libcall_names;
use cranelift_object::{ObjectBuilder, ObjectModule};

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BackendError {
    InvalidModule(String),
    BytecodeDecode(String),
    BytecodeLowering(String),
    UnsupportedTarget(String),
    Backend(String),
    InvalidArtifact(String),
    InvalidManifest(String),
}

impl std::fmt::Display for BackendError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(formatter, "{self:?}")
    }
}

impl std::error::Error for BackendError {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ObjectArtifact {
    target_triple: String,
    bytes: Vec<u8>,
}

impl ObjectArtifact {
    pub fn target_triple(&self) -> &str {
        &self.target_triple
    }

    pub fn bytes(&self) -> &[u8] {
        &self.bytes
    }

    pub fn into_bytes(self) -> Vec<u8> {
        self.bytes
    }
}

/// Decode THXB v1 bytecode, build verified core IR, and emit a relocatable ELF object.
///
/// This is the supported native compilation path for the current bytecode frontend.
/// It deliberately does not execute the artifact or alter the VM runtime path.
pub fn emit_bytecode_object(
    bytecode: &[u8],
    target_triple: &str,
) -> Result<ObjectArtifact, BackendError> {
    let decoded = thangix_core::bytecode::decode_program(bytecode)
        .map_err(|error| BackendError::BytecodeDecode(error.to_string()))?;
    let function = thangix_core::ir_builder::build_ir(&decoded)
        .map_err(|error| BackendError::BytecodeLowering(error.to_string()))?;
    let module = ir::Module {
        functions: vec![function],
    };
    emit_object(&module, target_triple)
}

/// Verify a complete core IR module and emit a relocatable ELF object.
///
/// V1 supports only the x86-64 and AArch64 Linux ELF targets. It does not load
/// or execute the resulting object and never allocates executable memory.
pub fn emit_object(
    source: &ir::Module,
    target_triple: &str,
) -> Result<ObjectArtifact, BackendError> {
    source
        .verify()
        .map_err(|error| BackendError::InvalidModule(format!("{error:?}")))?;

    let expected_machine = match target_triple {
        "x86_64-unknown-linux-gnu" => 62_u16,
        "aarch64-unknown-linux-gnu" => 183_u16,
        other => return Err(BackendError::UnsupportedTarget(other.to_owned())),
    };

    let isa_builder = isa::lookup_by_name(target_triple)
        .map_err(|error| BackendError::Backend(error.to_string()))?;
    let isa = isa_builder
        .finish(settings::Flags::new(settings::builder()))
        .map_err(|error| BackendError::Backend(error.to_string()))?;
    let builder = ObjectBuilder::new(isa, "thangix_native_backend", default_libcall_names())
        .map_err(|error| BackendError::Backend(error.to_string()))?;
    let mut module = ObjectModule::new(builder);

    lowering::define_module(&mut module, source)
        .map_err(|error| BackendError::Backend(error.to_string()))?;
    let bytes = module
        .finish()
        .emit()
        .map_err(|error| BackendError::Backend(error.to_string()))?;

    validate_elf_object(&bytes, expected_machine)?;

    Ok(ObjectArtifact {
        target_triple: target_triple.to_owned(),
        bytes,
    })
}

fn validate_elf_object(bytes: &[u8], expected_machine: u16) -> Result<(), BackendError> {
    if bytes.len() < 64 || &bytes[0..4] != b"\x7fELF" {
        return Err(BackendError::InvalidArtifact(
            "object does not contain a complete ELF header".to_owned(),
        ));
    }
    if bytes[4] != 2 || bytes[5] != 1 {
        return Err(BackendError::InvalidArtifact(
            "object is not 64-bit little-endian ELF".to_owned(),
        ));
    }
    if u16::from_le_bytes([bytes[16], bytes[17]]) != 1 {
        return Err(BackendError::InvalidArtifact(
            "ELF artifact is not relocatable".to_owned(),
        ));
    }
    let actual_machine = u16::from_le_bytes([bytes[18], bytes[19]]);
    if actual_machine != expected_machine {
        return Err(BackendError::InvalidArtifact(format!(
            "ELF machine mismatch: expected {expected_machine}, got {actual_machine}"
        )));
    }
    Ok(())
}

#[cfg(test)]
#[path = "elf_admission_tests.rs"]
mod elf_admission_tests;
