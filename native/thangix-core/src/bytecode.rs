//! Strict decoder for the THXB v1 binary bytecode envelope.

use crate::vm::{Instruction, Opcode, MAX_INSTRUCTIONS, MAX_LOCALS};
use std::fmt;

pub const MAGIC: &[u8; 4] = b"THXB";
pub const FORMAT_MAJOR: u16 = 1;
pub const FORMAT_MINOR: u16 = 0;
pub const HEADER_SIZE: usize = 16;
pub const INSTRUCTION_SIZE: usize = 9;
pub const MAX_BYTECODE_BYTES: usize = HEADER_SIZE + MAX_INSTRUCTIONS * INSTRUCTION_SIZE;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DecodeError {
    InvalidLength,
    InvalidMagic,
    UnsupportedVersion,
    InvalidInstructionCount,
    TooManyLocals,
    UnknownOpcode,
    InvalidOperand,
    InvalidJumpTarget,
    MissingHalt,
}

impl fmt::Display for DecodeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:?}", self)
    }
}

impl std::error::Error for DecodeError {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DecodedProgram {
    pub instructions: Vec<Instruction>,
    pub local_count: usize,
}

fn read_u16(bytes: &[u8], offset: usize) -> u16 {
    u16::from_le_bytes([bytes[offset], bytes[offset + 1]])
}

fn read_u32(bytes: &[u8], offset: usize) -> u32 {
    u32::from_le_bytes([
        bytes[offset],
        bytes[offset + 1],
        bytes[offset + 2],
        bytes[offset + 3],
    ])
}

fn decode_opcode(value: u8) -> Result<Opcode, DecodeError> {
    match value {
        0x01 => Ok(Opcode::ConstInt),
        0x02 => Ok(Opcode::ConstBool),
        0x03 => Ok(Opcode::LoadLocal),
        0x04 => Ok(Opcode::StoreLocal),
        0x10 => Ok(Opcode::Add),
        0x11 => Ok(Opcode::Sub),
        0x12 => Ok(Opcode::Mul),
        0x13 => Ok(Opcode::Div),
        0x14 => Ok(Opcode::Mod),
        0x15 => Ok(Opcode::Neg),
        0x16 => Ok(Opcode::Not),
        0x20 => Ok(Opcode::Equal),
        0x21 => Ok(Opcode::Less),
        0x22 => Ok(Opcode::LessEqual),
        0x23 => Ok(Opcode::Greater),
        0x24 => Ok(Opcode::GreaterEqual),
        0x30 => Ok(Opcode::Jump),
        0x31 => Ok(Opcode::JumpIfFalse),
        0x40 => Ok(Opcode::Pop),
        0xff => Ok(Opcode::Halt),
        _ => Err(DecodeError::UnknownOpcode),
    }
}

fn validate_instruction(
    opcode: Opcode,
    operand: i64,
    index: usize,
    instruction_count: usize,
    local_count: usize,
) -> Result<(), DecodeError> {
    match opcode {
        Opcode::ConstBool if operand != 0 && operand != 1 => {
            return Err(DecodeError::InvalidOperand);
        }
        Opcode::LoadLocal | Opcode::StoreLocal => {
            let local = usize::try_from(operand).map_err(|_| DecodeError::InvalidOperand)?;
            if local >= local_count {
                return Err(DecodeError::InvalidOperand);
            }
        }
        Opcode::Jump | Opcode::JumpIfFalse => {
            let target = usize::try_from(operand).map_err(|_| DecodeError::InvalidJumpTarget)?;
            if target >= instruction_count {
                return Err(DecodeError::InvalidJumpTarget);
            }
        }
        Opcode::ConstInt | Opcode::ConstBool => {}
        _ if operand != 0 => return Err(DecodeError::InvalidOperand),
        _ => {}
    }
    if opcode == Opcode::Halt && index + 1 != instruction_count {
        return Err(DecodeError::MissingHalt);
    }
    Ok(())
}

/// Decode and fully validate a THXB v1 program before allocating its instruction vector.
pub fn decode_program(bytes: &[u8]) -> Result<DecodedProgram, DecodeError> {
    if bytes.len() < HEADER_SIZE || bytes.len() > MAX_BYTECODE_BYTES {
        return Err(DecodeError::InvalidLength);
    }
    if &bytes[0..4] != MAGIC {
        return Err(DecodeError::InvalidMagic);
    }
    if read_u16(bytes, 4) != FORMAT_MAJOR || read_u16(bytes, 6) != FORMAT_MINOR {
        return Err(DecodeError::UnsupportedVersion);
    }

    let instruction_count = read_u32(bytes, 8) as usize;
    let local_count = read_u32(bytes, 12) as usize;
    if instruction_count == 0 || instruction_count > MAX_INSTRUCTIONS {
        return Err(DecodeError::InvalidInstructionCount);
    }
    if local_count > MAX_LOCALS {
        return Err(DecodeError::TooManyLocals);
    }
    let expected_length = HEADER_SIZE
        .checked_add(
            instruction_count
                .checked_mul(INSTRUCTION_SIZE)
                .ok_or(DecodeError::InvalidLength)?,
        )
        .ok_or(DecodeError::InvalidLength)?;
    if bytes.len() != expected_length {
        return Err(DecodeError::InvalidLength);
    }

    let mut instructions = Vec::with_capacity(instruction_count);
    for index in 0..instruction_count {
        let offset = HEADER_SIZE + index * INSTRUCTION_SIZE;
        let opcode = decode_opcode(bytes[offset])?;
        let operand = i64::from_le_bytes([
            bytes[offset + 1],
            bytes[offset + 2],
            bytes[offset + 3],
            bytes[offset + 4],
            bytes[offset + 5],
            bytes[offset + 6],
            bytes[offset + 7],
            bytes[offset + 8],
        ]);
        validate_instruction(opcode, operand, index, instruction_count, local_count)?;
        instructions.push(Instruction::new(opcode, operand));
    }
    if instructions.last().map(|item| item.opcode) != Some(Opcode::Halt) {
        return Err(DecodeError::MissingHalt);
    }
    Ok(DecodedProgram {
        instructions,
        local_count,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Vec<u8> {
        let mut bytes = Vec::from(*MAGIC);
        bytes.extend_from_slice(&FORMAT_MAJOR.to_le_bytes());
        bytes.extend_from_slice(&FORMAT_MINOR.to_le_bytes());
        bytes.extend_from_slice(&2_u32.to_le_bytes());
        bytes.extend_from_slice(&0_u32.to_le_bytes());
        bytes.push(0x01);
        bytes.extend_from_slice(&42_i64.to_le_bytes());
        bytes.push(0xff);
        bytes.extend_from_slice(&0_i64.to_le_bytes());
        bytes
    }

    #[test]
    fn decodes_valid_program() {
        let decoded = decode_program(&sample()).unwrap();
        assert_eq!(decoded.local_count, 0);
        assert_eq!(
            decoded.instructions,
            vec![
                Instruction::new(Opcode::ConstInt, 42),
                Instruction::simple(Opcode::Halt),
            ]
        );
    }

    #[test]
    fn rejects_bad_framing_and_versions() {
        assert_eq!(
            decode_program(&[0; HEADER_SIZE - 1]),
            Err(DecodeError::InvalidLength)
        );
        let mut bytes = sample();
        bytes[0] = b'X';
        assert_eq!(decode_program(&bytes), Err(DecodeError::InvalidMagic));
        let mut bytes = sample();
        bytes[4] = 2;
        assert_eq!(decode_program(&bytes), Err(DecodeError::UnsupportedVersion));
        let mut bytes = sample();
        bytes.pop();
        assert_eq!(decode_program(&bytes), Err(DecodeError::InvalidLength));
    }

    #[test]
    fn rejects_unknown_opcode_bad_operand_and_nonterminal_halt() {
        let mut bytes = sample();
        bytes[HEADER_SIZE] = 0x7e;
        assert_eq!(decode_program(&bytes), Err(DecodeError::UnknownOpcode));
        let mut bytes = sample();
        bytes[HEADER_SIZE] = 0x02;
        bytes[HEADER_SIZE + 1] = 2;
        assert_eq!(decode_program(&bytes), Err(DecodeError::InvalidOperand));
        let mut bytes = sample();
        bytes[HEADER_SIZE] = 0xff;
        bytes[HEADER_SIZE + 1..HEADER_SIZE + INSTRUCTION_SIZE].fill(0);
        assert_eq!(decode_program(&bytes), Err(DecodeError::MissingHalt));
    }

    #[test]
    fn rejects_invalid_jump_and_local_references() {
        let mut bytes = sample();
        bytes[HEADER_SIZE] = 0x30;
        bytes[HEADER_SIZE + 1] = 9;
        assert_eq!(decode_program(&bytes), Err(DecodeError::InvalidJumpTarget));
        let mut bytes = sample();
        bytes[HEADER_SIZE] = 0x03;
        assert_eq!(decode_program(&bytes), Err(DecodeError::InvalidOperand));
    }
}
