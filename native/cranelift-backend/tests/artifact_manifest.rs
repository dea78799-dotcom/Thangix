use thangix_core::ir::{
    BasicBlock, BlockId, Function, Instruction, InstructionKind, Module, Terminator, ValueId,
    ValueType,
};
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
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(0)),
                }),
            }],
        }],
    };
    emit_object(&module, "x86_64-unknown-linux-gnu").expect("emit test object")
}

#[test]
fn manifest_records_artifact_identity_and_supported_abi_version() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 0));

    assert_eq!(manifest.manifest_version(), 2);
    assert_eq!(manifest.abi_version(), AbiVersion::new(1, 0));
    assert_eq!(manifest.target_triple(), "x86_64-unknown-linux-gnu");
    assert_eq!(manifest.object_format(), "elf64-little-endian");
    assert_eq!(manifest.entry_symbol(), "thangix_entry");
    assert_eq!(manifest.object_size(), artifact.bytes().len() as u64);
    assert_eq!(manifest.checksum_algorithm(), "sha256+crc32");
    assert!(manifest.sha256_digest().is_some());
    manifest
        .validate_artifact(&artifact, AbiVersion::new(1, 0))
        .expect("fresh manifest validates against its artifact");
}

#[test]
fn manifest_rejects_artifact_byte_corruption() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 0));
    let last = artifact.bytes().len() - 1;
    let mut bytes = artifact.bytes().to_vec();
    bytes[last] ^= 0x01;
    let target = artifact.target_triple();

    assert!(matches!(
        manifest.validate_bytes(target, &bytes, AbiVersion::new(1, 0)),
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

#[test]
fn manifest_binary_encoding_round_trips_exactly() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 0));
    let encoded = manifest.to_bytes().expect("encode manifest");
    let decoded = ArtifactManifest::from_bytes(&encoded).expect("decode manifest");

    assert_eq!(decoded, manifest);
    decoded
        .validate_artifact(&artifact, AbiVersion::new(1, 0))
        .expect("decoded manifest validates the original object");
}

#[test]
fn manifest_rejects_target_triple_mismatch() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 0));

    assert!(matches!(
        manifest.validate_bytes(
            "aarch64-unknown-linux-gnu",
            artifact.bytes(),
            AbiVersion::new(1, 0)
        ),
        Err(BackendError::InvalidManifest(_))
    ));
}

#[test]
fn manifest_rejects_sha256_mismatch_even_when_crc32_is_recomputed() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 0));
    let mut object = artifact.bytes().to_vec();
    let last = object.len() - 1;
    object[last] ^= 0x01;

    let mut encoded = manifest.to_bytes().expect("encode manifest");
    let checksum_offset = encoded.len() - 36;
    encoded[checksum_offset..checksum_offset + 4]
        .copy_from_slice(&crc32fast::hash(&object).to_le_bytes());
    let decoded = ArtifactManifest::from_bytes(&encoded).expect("decode modified CRC32");

    assert!(matches!(
        decoded.validate_bytes(artifact.target_triple(), &object, AbiVersion::new(1, 0)),
        Err(BackendError::InvalidManifest(_))
    ));
}

#[test]
fn manifest_v2_preserves_validation_of_legacy_v1_manifests() {
    let artifact = artifact();
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 0));
    let mut encoded = manifest.to_bytes().expect("encode v2 manifest");
    encoded[4..6].copy_from_slice(&1_u16.to_le_bytes());
    encoded.truncate(encoded.len() - 32);

    let legacy = ArtifactManifest::from_bytes(&encoded).expect("decode legacy v1 manifest");

    assert_eq!(legacy.manifest_version(), 1);
    assert_eq!(legacy.checksum_algorithm(), "crc32");
    assert!(legacy.sha256_digest().is_none());
    legacy
        .validate_artifact(&artifact, AbiVersion::new(1, 0))
        .expect("legacy v1 manifest remains valid");
}
