use thangix_core::bytecode::{decode_program, DecodeError, HEADER_SIZE, INSTRUCTION_SIZE};
use thangix_core::vm::{execute, Value, DEFAULT_MAX_STEPS};

fn encode_header(instruction_count: u32, local_count: u32) -> Vec<u8> {
    let mut bytes = b"THXB".to_vec();
    bytes.extend_from_slice(&1_u16.to_le_bytes());
    bytes.extend_from_slice(&0_u16.to_le_bytes());
    bytes.extend_from_slice(&instruction_count.to_le_bytes());
    bytes.extend_from_slice(&local_count.to_le_bytes());
    bytes
}

fn push_instruction(bytes: &mut Vec<u8>, opcode: u8, operand: i64) {
    bytes.push(opcode);
    bytes.extend_from_slice(&operand.to_le_bytes());
}

#[test]
fn decodes_and_executes_python_encoder_compatible_program() {
    let mut bytes = encode_header(4, 0);
    push_instruction(&mut bytes, 0x01, 6);
    push_instruction(&mut bytes, 0x01, 7);
    push_instruction(&mut bytes, 0x10, 0);
    push_instruction(&mut bytes, 0xff, 0);
    assert_eq!(bytes.len(), HEADER_SIZE + 4 * INSTRUCTION_SIZE);
    let program = decode_program(&bytes).unwrap();
    let result = execute(
        &program.instructions,
        program.local_count,
        DEFAULT_MAX_STEPS,
    )
    .unwrap();
    assert_eq!(result.value, Some(Value::Int(13)));
}

#[test]
fn decoder_fails_closed_for_declared_length_mismatch() {
    let mut bytes = encode_header(2, 0);
    push_instruction(&mut bytes, 0xff, 0);
    assert_eq!(decode_program(&bytes), Err(DecodeError::InvalidLength));
}

#[test]
fn decoder_validates_declared_local_count_before_execution() {
    let mut bytes = encode_header(2, 1);
    push_instruction(&mut bytes, 0x03, 0);
    push_instruction(&mut bytes, 0xff, 0);
    let program = decode_program(&bytes).unwrap();
    assert_eq!(program.local_count, 1);
    let result = execute(
        &program.instructions,
        program.local_count,
        DEFAULT_MAX_STEPS,
    );
    assert!(result.is_err());
}
