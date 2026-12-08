use std::slice;

/* Test-only fixed THXR v1 schema validator. No dynamic symbols or runtime loader. */
#[no_mangle]
pub unsafe extern "C" fn thangix_thxr_validate_echo(
    input: *const u8,
    input_length: usize,
    output: *mut u8,
    output_capacity: usize,
) -> usize {
    const EXPECTED: [u8; 34] = [
        0x54, 0x48, 0x58, 0x52,
        0x01, 0x00, 0x00, 0x00,
        0x34, 0x12, 0x00, 0x00,
        0x02, 0x00,
        0x03, 0x00,
        0x0e, 0x00, 0x00, 0x00,
        0xd6, 0xff, 0xff, 0xff,
        0x01,
        0x05, 0x00, 0x00, 0x00,
        0x68, 0x65, 0x6c, 0x6c, 0x6f,
    ];
    if input.is_null() || output.is_null()
        || input_length != EXPECTED.len()
        || output_capacity < EXPECTED.len()
    {
        return 0;
    }
    let source = unsafe { slice::from_raw_parts(input, input_length) };
    if source != EXPECTED {
        return 0;
    }
    let destination = unsafe { slice::from_raw_parts_mut(output, output_capacity) };
    destination[..EXPECTED.len()].copy_from_slice(source);
    EXPECTED.len()
}
