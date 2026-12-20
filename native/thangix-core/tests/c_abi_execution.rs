use thangix_core::abi::*;

fn program(instructions: &[(u8, i64)]) -> Vec<u8> {
    let mut bytes = b"THXB".to_vec();
    bytes.extend_from_slice(&1_u16.to_le_bytes());
    bytes.extend_from_slice(&0_u16.to_le_bytes());
    bytes.extend_from_slice(&(instructions.len() as u32).to_le_bytes());
    bytes.extend_from_slice(&0_u32.to_le_bytes());
    for (opcode, operand) in instructions {
        bytes.push(*opcode);
        bytes.extend_from_slice(&operand.to_le_bytes());
    }
    bytes
}

#[test]
fn executes_integer_program_and_reports_metrics() {
    let bytes = program(&[(0x01, 6), (0x01, 7), (0x10, 0), (0xff, 0)]);
    let mut output = ThangixExecutionResult::default();
    // SAFETY: pointers refer to valid buffers for the duration of this call.
    let status =
        unsafe { thangix_execute_bytecode_v1(bytes.as_ptr(), bytes.len(), 100, &mut output) };
    assert_eq!(status, EXEC_STATUS_OK);
    assert_eq!(output.value_kind, 1);
    assert_eq!(output.value_i64, 13);
    assert_eq!(output.steps, 4);
    assert_eq!(output.max_stack_depth, 2);
}

#[test]
fn returns_boolean_in_fixed_width_result() {
    let bytes = program(&[(0x02, 1), (0xff, 0)]);
    let mut output = ThangixExecutionResult::default();
    // SAFETY: pointers refer to valid buffers for the duration of this call.
    let status =
        unsafe { thangix_execute_bytecode_v1(bytes.as_ptr(), bytes.len(), 10, &mut output) };
    assert_eq!(status, EXEC_STATUS_OK);
    assert_eq!(output.value_kind, 2);
    assert_eq!(output.value_i64, 1);
}

#[test]
fn reports_arithmetic_overflow_as_a_distinct_status() {
    let bytes = program(&[(0x01, i64::MAX), (0x01, 1), (0x10, 0), (0xff, 0)]);
    let mut output = ThangixExecutionResult::default();
    // SAFETY: pointers refer to valid buffers for the duration of this call.
    let status =
        unsafe { thangix_execute_bytecode_v1(bytes.as_ptr(), bytes.len(), 10, &mut output) };
    assert_eq!(status, EXEC_STATUS_ARITHMETIC_OVERFLOW);
    assert_eq!(output, ThangixExecutionResult::default());
}

#[test]
fn fails_closed_and_initializes_output_on_errors() {
    let mut output = ThangixExecutionResult {
        value_kind: 99,
        value_i64: 99,
        steps: 99,
        max_stack_depth: 99,
    };
    // SAFETY: output is writable; null bytecode is explicitly rejected.
    let status = unsafe { thangix_execute_bytecode_v1(std::ptr::null(), 16, 10, &mut output) };
    assert_eq!(status, EXEC_STATUS_NULL_POINTER);
    assert_eq!(output, ThangixExecutionResult::default());

    let bad = [0_u8; 16];
    // SAFETY: bad is readable and output is writable.
    let status = unsafe { thangix_execute_bytecode_v1(bad.as_ptr(), bad.len(), 10, &mut output) };
    assert_eq!(status, EXEC_STATUS_INVALID_BYTECODE);
    assert_eq!(output, ThangixExecutionResult::default());

    let good = program(&[(0xff, 0)]);
    // SAFETY: good is readable and output is writable.
    let status = unsafe { thangix_execute_bytecode_v1(good.as_ptr(), good.len(), 0, &mut output) };
    assert_eq!(status, EXEC_STATUS_INVALID_BUDGET);
}

#[test]
fn enforces_step_budget_and_maps_vm_errors() {
    let looping = program(&[(0x30, 0), (0xff, 0)]);
    let mut output = ThangixExecutionResult::default();
    // SAFETY: buffers remain valid for this call.
    let status =
        unsafe { thangix_execute_bytecode_v1(looping.as_ptr(), looping.len(), 5, &mut output) };
    assert_eq!(status, EXEC_STATUS_STEP_LIMIT);

    let underflow = program(&[(0x10, 0), (0xff, 0)]);
    // SAFETY: buffers remain valid for this call.
    let status =
        unsafe { thangix_execute_bytecode_v1(underflow.as_ptr(), underflow.len(), 5, &mut output) };
    assert_eq!(status, EXEC_STATUS_VM_ERROR);
}

#[test]
fn rejects_null_output_and_oversized_budget() {
    let bytes = program(&[(0xff, 0)]);
    // SAFETY: null output is rejected before dereference.
    let status = unsafe {
        thangix_execute_bytecode_v1(bytes.as_ptr(), bytes.len(), 1, std::ptr::null_mut())
    };
    assert_eq!(status, EXEC_STATUS_NULL_POINTER);

    let mut output = ThangixExecutionResult::default();
    // SAFETY: pointers refer to valid buffers.
    let status = unsafe {
        thangix_execute_bytecode_v1(
            bytes.as_ptr(),
            bytes.len(),
            ABI_EXEC_MAX_STEPS + 1,
            &mut output,
        )
    };
    assert_eq!(status, EXEC_STATUS_INVALID_BUDGET);
}
