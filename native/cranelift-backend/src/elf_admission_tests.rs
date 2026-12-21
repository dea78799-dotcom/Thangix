use super::{emit_object, ir, validate_elf_object};
use ir::{
    BasicBlock, BlockId, Function, Instruction, InstructionKind, Module, Terminator, ValueId,
    ValueType,
};

fn sample_module() -> Module {
    Module {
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
    }
}

fn write_u16(bytes: &mut [u8], offset: usize, value: u16) {
    bytes[offset..offset + 2].copy_from_slice(&value.to_le_bytes());
}

fn write_u64(bytes: &mut [u8], offset: usize, value: u64) {
    bytes[offset..offset + 8].copy_from_slice(&value.to_le_bytes());
}

#[test]
fn admission_accepts_emitted_objects_for_both_supported_linux_architectures() {
    for (target, machine) in [
        ("x86_64-unknown-linux-gnu", 62),
        ("aarch64-unknown-linux-gnu", 183),
    ] {
        let artifact = emit_object(&sample_module(), target).expect("emit target object");
        validate_elf_object(artifact.bytes(), machine).expect("admit emitted object");
    }
}

#[test]
fn admission_rejects_section_header_offset_outside_the_object() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    write_u64(&mut bytes, 40, u64::MAX);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_truncated_section_header_table() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    let truncated_offset = (bytes.len() - 1) as u64;
    write_u64(&mut bytes, 40, truncated_offset);
    write_u16(&mut bytes, 58, 64);
    write_u16(&mut bytes, 60, 1);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_impossible_section_count() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    write_u16(&mut bytes, 60, u16::MAX);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_unsupported_elf_header_size() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    write_u16(&mut bytes, 52, 63);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_unsupported_section_header_entry_size() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    write_u16(&mut bytes, 58, 56);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_out_of_range_section_name_table_index() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    let section_count = u16::from_le_bytes([bytes[60], bytes[61]]);
    write_u16(&mut bytes, 62, section_count);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_objects_above_the_size_limit() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = vec![0; 16 * 1024 * 1024 + 1];
    bytes[..artifact.bytes().len()].copy_from_slice(artifact.bytes());

    assert!(validate_elf_object(&bytes, 62).is_err());
}
