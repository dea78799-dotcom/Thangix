use thangix_core::vm::{execute, Instruction, Opcode, Value, DEFAULT_MAX_STEPS};

#[test]
fn public_vm_api_executes_a_small_program() {
    let program = [
        Instruction::new(Opcode::ConstInt, 19),
        Instruction::new(Opcode::ConstInt, 23),
        Instruction::simple(Opcode::Add),
        Instruction::simple(Opcode::Halt),
    ];
    let result = execute(&program, 0, DEFAULT_MAX_STEPS).unwrap();
    assert_eq!(result.value, Some(Value::Int(42)));
}
