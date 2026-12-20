//! Stable C ABI for validating and executing bounded THXB v1 programs.

use crate::bytecode::{decode_program, MAX_BYTECODE_BYTES};
use crate::vm::{execute, Value, VmError, DEFAULT_MAX_STEPS};
use std::slice;

pub const ABI_EXEC_MAX_STEPS: u64 = 10_000_000;
pub const EXEC_STATUS_OK: i32 = 0;
pub const EXEC_STATUS_NULL_POINTER: i32 = 1;
pub const EXEC_STATUS_INVALID_LENGTH: i32 = 2;
pub const EXEC_STATUS_INVALID_BUDGET: i32 = 3;
pub const EXEC_STATUS_INVALID_BYTECODE: i32 = 10;
pub const EXEC_STATUS_STEP_LIMIT: i32 = 11;
pub const EXEC_STATUS_VM_ERROR: i32 = 12;
pub const EXEC_STATUS_ARITHMETIC_OVERFLOW: i32 = 13;

#[repr(C)]
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct ThangixExecutionResult {
    pub value_kind: u32,
    pub value_i64: i64,
    pub steps: u64,
    pub max_stack_depth: u64,
}

fn map_vm_error(error: VmError) -> i32 {
    match error {
        VmError::StepLimitExceeded => EXEC_STATUS_STEP_LIMIT,
        VmError::ArithmeticOverflow => EXEC_STATUS_ARITHMETIC_OVERFLOW,
        _ => EXEC_STATUS_VM_ERROR,
    }
}

/// Execute a borrowed THXB v1 buffer. No pointer is retained and no host
/// capabilities are exposed. A non-null output is initialized on error paths.
///
/// # Safety
/// result must be writable, properly aligned, and must not overlap bytecode.
/// If bytecode_length is nonzero, bytecode must be readable for that length
/// during this call. The caller retains ownership of both buffers.
#[no_mangle]
pub unsafe extern "C" fn thangix_execute_bytecode_v1(
    bytecode: *const u8,
    bytecode_length: usize,
    max_steps: u64,
    result: *mut ThangixExecutionResult,
) -> i32 {
    if result.is_null() {
        return EXEC_STATUS_NULL_POINTER;
    }
    // SAFETY: The caller contract requires a valid writable result pointer.
    unsafe { result.write(ThangixExecutionResult::default()) };

    if bytecode.is_null() {
        return EXEC_STATUS_NULL_POINTER;
    }
    if !(16..=MAX_BYTECODE_BYTES).contains(&bytecode_length) {
        return EXEC_STATUS_INVALID_LENGTH;
    }
    if max_steps == 0 || max_steps > ABI_EXEC_MAX_STEPS {
        return EXEC_STATUS_INVALID_BUDGET;
    }

    // SAFETY: The caller guarantees a readable bytecode buffer of this length.
    let bytes = unsafe { slice::from_raw_parts(bytecode, bytecode_length) };
    let program = match decode_program(bytes) {
        Ok(program) => program,
        Err(_) => return EXEC_STATUS_INVALID_BYTECODE,
    };
    let execution = match execute(&program.instructions, program.local_count, max_steps) {
        Ok(execution) => execution,
        Err(error) => return map_vm_error(error),
    };

    let mut output = ThangixExecutionResult {
        value_kind: 0,
        value_i64: 0,
        steps: execution.steps,
        max_stack_depth: execution.max_stack_depth as u64,
    };
    match execution.value {
        Some(Value::Int(value)) => {
            output.value_kind = 1;
            output.value_i64 = value;
        }
        Some(Value::Bool(value)) => {
            output.value_kind = 2;
            output.value_i64 = if value { 1 } else { 0 };
        }
        None => {}
    }
    // SAFETY: Same writable output pointer validated at function entry.
    unsafe { result.write(output) };
    EXEC_STATUS_OK
}

#[no_mangle]
pub extern "C" fn thangix_execution_max_steps_v1() -> u64 {
    ABI_EXEC_MAX_STEPS
}

#[no_mangle]
pub extern "C" fn thangix_execution_default_steps_v1() -> u64 {
    DEFAULT_MAX_STEPS
}
