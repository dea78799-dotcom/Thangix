use thangix_core::ir::{BasicBlock, BlockId, Function, Instruction, InstructionKind, Module, Terminator, ValueId, ValueType};
use thangix_cranelift_backend::{AbiVersion, ArtifactManifest, BackendError, emit_object};

fn artifact() -> thangix_cranelift_backend::ObjectArtifact {
    let module = Module {
        functions: vec![Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![Instruction {
                    result: ValueId(0),
                    kind: InstructionKind::ConstI64(42),
                }],
                terminator: Some(Terminator::Return { value: Some(ValueId(0)) }),
            }],
        }],
    };
    emit_object(&module, "x86_64-unknown-linux-gnu").expect("emit test object")
}

#[test]
fn manifest_records_artifact_identity_and_supported_abi_version() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 0));

    assert_eq!(manifest.manifest_version(), 1);
    assert_eq!(manifest.abi_version(), AbiVersion::new(1, 0));
    assert_eq!(manifest.target_triple(), "x86_64-unknown-linux-gnu");
    assert_eq!(manifest.object_format(), "elf64-little-endian");
    assert_eq!(manifest.entry_symbol(), "thangix_entry");
    assert_eq!(manifest.object_size(), artifact.bytes().len() as u64);
    assert_eq!(manifest.checksum_algorithm(), "crc32");
    manifest
        .validate_artifact(&artifact, AbiVersion::new(1, 0))
        .expect("fresh manifest validates against its artifact");
}

#[test]
fn manifest_rejects_artifact_byte_corruption() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 0));
    let mut corrupted = artifact.clone();
    let last = corrupted.bytes().len() - 1;
    let mut bytes = corrupted.into_bytes();
    bytes[last] ^= 0x01;
    let corrupted = thangix_cranelift_backend::ObjectArtifact::from_parts_for_test(
        "x86_64-unknown-linux-gnu",
        bytes,
    );

    assert!(matches!(
        manifest.validate_artifact(&corrupted, AbiVersion::new(1, 0)),
        Err(BackendError::InvalidManifest(_))
    ));
}

#[test]
fn manifest_rejects_incompatible_abi_major_versions() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(2, 0));

    assert!(matches!(
        manifest.validate_artifact(&artifact, AbiVersion::new(1, 9)),
        Err(BackendError::InvalidManifest(_))
    ));
}

#[test]
fn manifest_rejects_artifacts_newer_than_the_supported_minor_version() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 2));

    assert!(matches!(
        manifest.validate_artifact(&artifact, AbiVersion::new(1, 1)),
        Err(BackendError::InvalidManifest(_))
    ));
}
