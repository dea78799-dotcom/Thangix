//! Native foundation for Thangix.
//!
//! This crate deliberately starts with a small, auditable ABI surface. It does not
//! load native modules, execute user code, or expose raw pointers to Thangix programs.

pub mod abi;
pub mod bytecode;
pub mod ir;
pub mod ir_builder;
pub mod vm;

use std::slice;

pub const ABI_VERSION: u32 = 1;
pub const THXR_HEADER_SIZE: usize = 20;
pub const THXR_MAX_RECORD_BYTES: usize = 1_048_576;
pub const THXR_MAX_FIELDS: u16 = 64;

pub const STATUS_OK: i32 = 0;
pub const STATUS_NULL_POINTER: i32 = 1;
pub const STATUS_INVALID_LENGTH: i32 = 2;
pub const STATUS_INVALID_MAGIC: i32 = 3;
pub const STATUS_UNSUPPORTED_VERSION: i32 = 4;
pub const STATUS_INVALID_SCHEMA: i32 = 5;
pub const STATUS_INVALID_FIELD_COUNT: i32 = 6;
pub const STATUS_INVALID_PAYLOAD_LENGTH: i32 = 7;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HeaderError {
    InvalidLength,
    InvalidMagic,
    UnsupportedVersion,
    InvalidSchema,
    InvalidFieldCount,
    InvalidPayloadLength,
}

/// Validate the fixed THXR v1 header without allocating or decoding field values.
///
/// This validates framing and schema identity fields only. It does not establish
/// that the payload matches a schema or that individual field values are valid.
pub fn validate_thxr_header(record: &[u8]) -> Result<(), HeaderError> {
    if !(THXR_HEADER_SIZE..=THXR_MAX_RECORD_BYTES).contains(&record.len()) {
        return Err(HeaderError::InvalidLength);
    }
    if &record[0..4] != b"THXR" {
        return Err(HeaderError::InvalidMagic);
    }

    let major = u16::from_le_bytes([record[4], record[5]]);
    let minor = u16::from_le_bytes([record[6], record[7]]);
    if major != 1 || minor != 0 {
        return Err(HeaderError::UnsupportedVersion);
    }

    let schema_id = u32::from_le_bytes([record[8], record[9], record[10], record[11]]);
    let schema_version = u16::from_le_bytes([record[12], record[13]]);
    if schema_id == 0 || schema_version == 0 {
        return Err(HeaderError::InvalidSchema);
    }

    let field_count = u16::from_le_bytes([record[14], record[15]]);
    if field_count == 0 || field_count > THXR_MAX_FIELDS {
        return Err(HeaderError::InvalidFieldCount);
    }

    let payload_length =
        u32::from_le_bytes([record[16], record[17], record[18], record[19]]) as usize;
    if payload_length != record.len() - THXR_HEADER_SIZE {
        return Err(HeaderError::InvalidPayloadLength);
    }

    Ok(())
}

fn status_for(error: HeaderError) -> i32 {
    match error {
        HeaderError::InvalidLength => STATUS_INVALID_LENGTH,
        HeaderError::InvalidMagic => STATUS_INVALID_MAGIC,
        HeaderError::UnsupportedVersion => STATUS_UNSUPPORTED_VERSION,
        HeaderError::InvalidSchema => STATUS_INVALID_SCHEMA,
        HeaderError::InvalidFieldCount => STATUS_INVALID_FIELD_COUNT,
        HeaderError::InvalidPayloadLength => STATUS_INVALID_PAYLOAD_LENGTH,
    }
}

#[no_mangle]
pub extern "C" fn thangix_abi_version() -> u32 {
    ABI_VERSION
}

/// Validate THXR v1 framing at a C ABI boundary.
///
/// # Safety
/// If record_length is nonzero, record must point to at least that many readable
/// bytes for the duration of this call. The caller retains ownership. The function
/// never stores the pointer or reads beyond the supplied length.
#[no_mangle]
pub unsafe extern "C" fn thangix_thxr_validate_header(
    record: *const u8,
    record_length: usize,
) -> i32 {
    if record.is_null() {
        return STATUS_NULL_POINTER;
    }
    if !(THXR_HEADER_SIZE..=THXR_MAX_RECORD_BYTES).contains(&record_length) {
        return STATUS_INVALID_LENGTH;
    }

    // SAFETY: The caller contract above requires a readable buffer of this length.
    let bytes = unsafe { slice::from_raw_parts(record, record_length) };
    match validate_thxr_header(bytes) {
        Ok(()) => STATUS_OK,
        Err(error) => status_for(error),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn valid_record() -> Vec<u8> {
        let mut record = vec![0_u8; THXR_HEADER_SIZE + 14];
        record[0..4].copy_from_slice(b"THXR");
        record[4..6].copy_from_slice(&1_u16.to_le_bytes());
        record[6..8].copy_from_slice(&0_u16.to_le_bytes());
        record[8..12].copy_from_slice(&0x1234_u32.to_le_bytes());
        record[12..14].copy_from_slice(&2_u16.to_le_bytes());
        record[14..16].copy_from_slice(&3_u16.to_le_bytes());
        record[16..20].copy_from_slice(&14_u32.to_le_bytes());
        record[20..].copy_from_slice(&[
            0xd6, 0xff, 0xff, 0xff, 0x01, 0x05, 0x00, 0x00, 0x00, 0x68, 0x65, 0x6c, 0x6c, 0x6f,
        ]);
        record
    }

    #[test]
    fn accepts_golden_thxr_v1_header() {
        assert_eq!(validate_thxr_header(&valid_record()), Ok(()));
    }

    #[test]
    fn rejects_short_and_oversized_records() {
        assert_eq!(
            validate_thxr_header(&[0; THXR_HEADER_SIZE - 1]),
            Err(HeaderError::InvalidLength)
        );
        assert_eq!(
            validate_thxr_header(&vec![0; THXR_MAX_RECORD_BYTES + 1]),
            Err(HeaderError::InvalidLength)
        );
    }

    #[test]
    fn rejects_invalid_magic_version_and_schema() {
        let mut record = valid_record();
        record[0] = b'X';
        assert_eq!(
            validate_thxr_header(&record),
            Err(HeaderError::InvalidMagic)
        );

        let mut record = valid_record();
        record[4] = 2;
        assert_eq!(
            validate_thxr_header(&record),
            Err(HeaderError::UnsupportedVersion)
        );

        let mut record = valid_record();
        record[8..12].copy_from_slice(&0_u32.to_le_bytes());
        assert_eq!(
            validate_thxr_header(&record),
            Err(HeaderError::InvalidSchema)
        );
    }

    #[test]
    fn rejects_invalid_field_count_and_payload_length() {
        let mut record = valid_record();
        record[14..16].copy_from_slice(&0_u16.to_le_bytes());
        assert_eq!(
            validate_thxr_header(&record),
            Err(HeaderError::InvalidFieldCount)
        );

        let mut record = valid_record();
        record[16..20].copy_from_slice(&13_u32.to_le_bytes());
        assert_eq!(
            validate_thxr_header(&record),
            Err(HeaderError::InvalidPayloadLength)
        );
    }

    #[test]
    fn c_abi_reports_status_without_taking_ownership() {
        let record = valid_record();
        // SAFETY: record.as_ptr() remains valid for record.len() bytes in this call.
        let status = unsafe { thangix_thxr_validate_header(record.as_ptr(), record.len()) };
        assert_eq!(status, STATUS_OK);
        assert_eq!(thangix_abi_version(), ABI_VERSION);
        // SAFETY: null is explicitly handled before any dereference.
        assert_eq!(
            unsafe { thangix_thxr_validate_header(std::ptr::null(), THXR_HEADER_SIZE) },
            STATUS_NULL_POINTER
        );
    }
}
