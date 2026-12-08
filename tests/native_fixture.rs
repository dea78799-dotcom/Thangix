#![allow(clippy::missing_safety_doc)]

use std::slice;

#[no_mangle]
pub unsafe extern "C" fn thangix_rust_reverse_bytes(
    input: *const u8,
    input_length: usize,
    output: *mut u8,
    output_capacity: usize,
) -> usize {
    if input_length > output_capacity {
        return usize::MAX;
    }
    let input_bytes = unsafe { slice::from_raw_parts(input, input_length) };
    let output_bytes = unsafe { slice::from_raw_parts_mut(output, output_capacity) };
    for (index, byte) in input_bytes.iter().rev().enumerate() {
        output_bytes[index] = *byte;
    }
    input_length
}
