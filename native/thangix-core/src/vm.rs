//! A bounded stack-based bytecode virtual machine.
//!
//! Version 1 intentionally supports integer and boolean values only. The VM is
//! isolated from the host: it has no filesystem, network, process, or FFI imports.

use std::collections::HashMap;
use std::fmt;

pub const MAX_INSTRUCTIONS: usize = 1_000_000;
pub const MAX_LOCALS: usize = 100_000;
pub const MAX_STACK: usize = 65_536;
pub const DEFAULT_MAX_STEPS: u64 = 1_000_000;
pub const MAX_MODULE_CALL_DEPTH: usize = 256;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Value {
    Int(i64),
    Bool(bool),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum Opcode {
    ConstInt = 0x01,
    ConstBool = 0x02,
    LoadLocal = 0x03,
    StoreLocal = 0x04,
    Add = 0x10,
    Sub = 0x11,
    Mul = 0x12,
    Div = 0x13,
    Mod = 0x14,
    Neg = 0x15,
    Not = 0x16,
    Equal = 0x20,
    Less = 0x21,
    LessEqual = 0x22,
    Greater = 0x23,
    GreaterEqual = 0x24,
    Jump = 0x30,
    JumpIfFalse = 0x31,
    Pop = 0x40,
    Halt = 0xff,
}

/// One decoded instruction. The operand is interpreted by the opcode.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Instruction {
    pub opcode: Opcode,
    pub operand: i64,
}

impl Instruction {
    pub const fn new(opcode: Opcode, operand: i64) -> Self {
        Self { opcode, operand }
    }

    pub const fn simple(opcode: Opcode) -> Self {
        Self { opcode, operand: 0 }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum VmError {
    ProgramTooLarge,
    TooManyLocals,
    InvalidArgumentCount,
    InvalidJumpTarget,
    InvalidOperand,
    StepLimitExceeded,
    StackOverflow,
    StackUnderflow,
    UninitializedLocal,
    TypeMismatch,
    DivisionByZero,
    ArithmeticOverflow,
    MissingHalt,
    InvalidModule,
    InvalidFunction,
    CallDepthExceeded,
}

impl fmt::Display for VmError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:?}", self)
    }
}

impl std::error::Error for VmError {}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct VmResult {
    pub value: Option<Value>,
    pub steps: u64,
    pub max_stack_depth: usize,
}

fn jump_target(operand: i64, code_len: usize) -> Result<usize, VmError> {
    let target = usize::try_from(operand).map_err(|_| VmError::InvalidJumpTarget)?;
    if target >= code_len {
        return Err(VmError::InvalidJumpTarget);
    }
    Ok(target)
}

fn local_index(operand: i64, local_count: usize) -> Result<usize, VmError> {
    let index = usize::try_from(operand).map_err(|_| VmError::InvalidOperand)?;
    if index >= local_count {
        return Err(VmError::InvalidOperand);
    }
    Ok(index)
}

/// Execute a verified, in-memory instruction sequence.
///
/// All memory is owned by this call. The VM enforces instruction, local, stack,
/// and step limits. Jump destinations are validated before the first instruction.
pub fn execute(
    code: &[Instruction],
    local_count: usize,
    max_steps: u64,
) -> Result<VmResult, VmError> {
    execute_internal(code, local_count, None, max_steps)
}

/// Execute a bytecode function with its input locals initialized from arguments.
pub fn execute_with_args(
    code: &[Instruction],
    local_count: usize,
    args: &[Value],
    max_steps: u64,
) -> Result<VmResult, VmError> {
    if args.len() != local_count {
        return Err(VmError::InvalidArgumentCount);
    }
    execute_internal(code, local_count, Some(args), max_steps)
}

fn execute_internal(
    code: &[Instruction],
    local_count: usize,
    args: Option<&[Value]>,
    max_steps: u64,
) -> Result<VmResult, VmError> {
    if code.is_empty() || code.len() > MAX_INSTRUCTIONS {
        return Err(VmError::ProgramTooLarge);
    }
    if local_count > MAX_LOCALS {
        return Err(VmError::TooManyLocals);
    }

    for instruction in code {
        match instruction.opcode {
            Opcode::Jump | Opcode::JumpIfFalse => {
                jump_target(instruction.operand, code.len())?;
            }
            Opcode::LoadLocal | Opcode::StoreLocal => {
                local_index(instruction.operand, local_count)?;
            }
            Opcode::ConstBool if instruction.operand != 0 && instruction.operand != 1 => {
                return Err(VmError::InvalidOperand);
            }
            _ => {}
        }
    }

    let mut stack: Vec<Value> = Vec::new();
    let mut locals: Vec<Option<Value>> = match args {
        Some(values) => values.iter().copied().map(Some).collect(),
        None => vec![None; local_count],
    };
    let mut pc = 0_usize;
    let mut steps = 0_u64;
    let mut max_stack_depth = 0_usize;

    loop {
        if steps >= max_steps {
            return Err(VmError::StepLimitExceeded);
        }
        let instruction = *code.get(pc).ok_or(VmError::MissingHalt)?;
        steps += 1;
        pc += 1;

        match instruction.opcode {
            Opcode::ConstInt => stack.push(Value::Int(instruction.operand)),
            Opcode::ConstBool => stack.push(Value::Bool(instruction.operand == 1)),
            Opcode::LoadLocal => {
                let index = local_index(instruction.operand, local_count)?;
                stack.push(locals[index].ok_or(VmError::UninitializedLocal)?);
            }
            Opcode::StoreLocal => {
                let index = local_index(instruction.operand, local_count)?;
                locals[index] = Some(stack.pop().ok_or(VmError::StackUnderflow)?);
            }
            Opcode::Add | Opcode::Sub | Opcode::Mul | Opcode::Div | Opcode::Mod => {
                let right = match stack.pop().ok_or(VmError::StackUnderflow)? {
                    Value::Int(value) => value,
                    Value::Bool(_) => return Err(VmError::TypeMismatch),
                };
                let left = match stack.pop().ok_or(VmError::StackUnderflow)? {
                    Value::Int(value) => value,
                    Value::Bool(_) => return Err(VmError::TypeMismatch),
                };
                let value = match instruction.opcode {
                    Opcode::Add => left.checked_add(right),
                    Opcode::Sub => left.checked_sub(right),
                    Opcode::Mul => left.checked_mul(right),
                    Opcode::Div => {
                        if right == 0 {
                            return Err(VmError::DivisionByZero);
                        }
                        left.checked_div(right)
                    }
                    Opcode::Mod => {
                        if right == 0 {
                            return Err(VmError::DivisionByZero);
                        }
                        left.checked_rem(right)
                    }
                    _ => unreachable!(),
                }
                .ok_or(VmError::ArithmeticOverflow)?;
                stack.push(Value::Int(value));
            }
            Opcode::Neg => {
                let value = match stack.pop().ok_or(VmError::StackUnderflow)? {
                    Value::Int(value) => value,
                    Value::Bool(_) => return Err(VmError::TypeMismatch),
                };
                stack.push(Value::Int(
                    value.checked_neg().ok_or(VmError::ArithmeticOverflow)?,
                ));
            }
            Opcode::Not => {
                let value = match stack.pop().ok_or(VmError::StackUnderflow)? {
                    Value::Bool(value) => value,
                    Value::Int(_) => return Err(VmError::TypeMismatch),
                };
                stack.push(Value::Bool(!value));
            }
            Opcode::Equal => {
                let right = stack.pop().ok_or(VmError::StackUnderflow)?;
                let left = stack.pop().ok_or(VmError::StackUnderflow)?;
                stack.push(Value::Bool(left == right));
            }
            Opcode::Less | Opcode::LessEqual | Opcode::Greater | Opcode::GreaterEqual => {
                let right = match stack.pop().ok_or(VmError::StackUnderflow)? {
                    Value::Int(value) => value,
                    Value::Bool(_) => return Err(VmError::TypeMismatch),
                };
                let left = match stack.pop().ok_or(VmError::StackUnderflow)? {
                    Value::Int(value) => value,
                    Value::Bool(_) => return Err(VmError::TypeMismatch),
                };
                let result = match instruction.opcode {
                    Opcode::Less => left < right,
                    Opcode::LessEqual => left <= right,
                    Opcode::Greater => left > right,
                    Opcode::GreaterEqual => left >= right,
                    _ => unreachable!(),
                };
                stack.push(Value::Bool(result));
            }
            Opcode::Jump => pc = jump_target(instruction.operand, code.len())?,
            Opcode::JumpIfFalse => {
                let condition = match stack.pop().ok_or(VmError::StackUnderflow)? {
                    Value::Bool(value) => value,
                    Value::Int(_) => return Err(VmError::TypeMismatch),
                };
                if !condition {
                    pc = jump_target(instruction.operand, code.len())?;
                }
            }
            Opcode::Pop => {
                stack.pop().ok_or(VmError::StackUnderflow)?;
            }
            Opcode::Halt => {
                return Ok(VmResult {
                    value: stack.last().copied(),
                    steps,
                    max_stack_depth,
                });
            }
        }

        if stack.len() > MAX_STACK {
            return Err(VmError::StackOverflow);
        }
        max_stack_depth = max_stack_depth.max(stack.len());
    }
}

/// Execute a verified target-independent IR module with a shared instruction budget.
///
/// Function calls are direct and statically non-recursive (enforced by module
/// verification). Runtime call depth is additionally capped to keep host stack
/// consumption bounded even for very long acyclic call chains.
pub fn execute_module(
    module: &crate::ir::Module,
    entry: crate::ir::FunctionId,
    args: &[Value],
    max_steps: u64,
) -> Result<VmResult, VmError> {
    module.verify().map_err(|_| VmError::InvalidModule)?;
    let function = module
        .functions
        .get(entry.0 as usize)
        .ok_or(VmError::InvalidFunction)?;
    if function.params.len() != args.len() {
        return Err(VmError::InvalidArgumentCount);
    }
    for (expected, actual) in function.params.iter().zip(args) {
        if !value_matches_type(*actual, *expected) {
            return Err(VmError::TypeMismatch);
        }
    }

    let mut steps = 0_u64;
    let value = execute_ir_function(module, entry, args, &mut steps, max_steps, 0)?;
    Ok(VmResult {
        value,
        steps,
        max_stack_depth: 0,
    })
}

fn value_matches_type(value: Value, ty: crate::ir::ValueType) -> bool {
    matches!(
        (value, ty),
        (Value::Int(_), crate::ir::ValueType::I64) | (Value::Bool(_), crate::ir::ValueType::Bool)
    )
}

fn read_ir_value(
    values: &HashMap<crate::ir::ValueId, Option<Value>>,
    id: crate::ir::ValueId,
) -> Result<Value, VmError> {
    values
        .get(&id)
        .copied()
        .flatten()
        .ok_or(VmError::TypeMismatch)
}

fn read_ir_optional_value(
    values: &HashMap<crate::ir::ValueId, Option<Value>>,
    id: crate::ir::ValueId,
) -> Result<Option<Value>, VmError> {
    values.get(&id).copied().ok_or(VmError::TypeMismatch)
}

fn charge_module_step(steps: &mut u64, max_steps: u64) -> Result<(), VmError> {
    if *steps >= max_steps {
        return Err(VmError::StepLimitExceeded);
    }
    *steps += 1;
    Ok(())
}

fn execute_ir_function(
    module: &crate::ir::Module,
    function_id: crate::ir::FunctionId,
    args: &[Value],
    steps: &mut u64,
    max_steps: u64,
    depth: usize,
) -> Result<Option<Value>, VmError> {
    use crate::ir::{InstructionKind, Terminator};

    if depth >= MAX_MODULE_CALL_DEPTH {
        return Err(VmError::CallDepthExceeded);
    }
    let function = module
        .functions
        .get(function_id.0 as usize)
        .ok_or(VmError::InvalidFunction)?;
    if function.params.len() != args.len()
        || function
            .params
            .iter()
            .zip(args)
            .any(|(ty, value)| !value_matches_type(*value, *ty))
    {
        return Err(VmError::InvalidArgumentCount);
    }

    let mut values: HashMap<crate::ir::ValueId, Option<Value>> = HashMap::new();
    let mut block_id = function.entry;
    let mut incoming = Vec::new();

    loop {
        let block = function
            .blocks
            .iter()
            .find(|block| block.id == block_id)
            .ok_or(VmError::InvalidModule)?;
        if incoming.len() != block.params.len() {
            return Err(VmError::InvalidModule);
        }
        for (parameter, value) in block.params.iter().zip(incoming.drain(..)) {
            values.insert(parameter.value, Some(value));
        }

        for instruction in &block.instructions {
            charge_module_step(steps, max_steps)?;
            let result = match &instruction.kind {
                InstructionKind::FunctionParam { index } => Some(
                    *args
                        .get(*index as usize)
                        .ok_or(VmError::InvalidArgumentCount)?,
                ),
                InstructionKind::Call {
                    function,
                    args: call_args,
                    ..
                } => {
                    let call_values = call_args
                        .iter()
                        .map(|id| read_ir_value(&values, *id))
                        .collect::<Result<Vec<_>, _>>()?;
                    execute_ir_function(
                        module,
                        *function,
                        &call_values,
                        steps,
                        max_steps,
                        depth + 1,
                    )?
                }
                InstructionKind::ConstI64(value) => Some(Value::Int(*value)),
                InstructionKind::ConstBool(value) => Some(Value::Bool(*value)),
                InstructionKind::AddChecked { lhs, rhs } => {
                    let lhs = match read_ir_value(&values, *lhs)? {
                        Value::Int(value) => value,
                        Value::Bool(_) => return Err(VmError::TypeMismatch),
                    };
                    let rhs = match read_ir_value(&values, *rhs)? {
                        Value::Int(value) => value,
                        Value::Bool(_) => return Err(VmError::TypeMismatch),
                    };
                    Some(Value::Int(
                        lhs.checked_add(rhs).ok_or(VmError::ArithmeticOverflow)?,
                    ))
                }
                InstructionKind::SubChecked { lhs, rhs } => {
                    let lhs = match read_ir_value(&values, *lhs)? {
                        Value::Int(value) => value,
                        Value::Bool(_) => return Err(VmError::TypeMismatch),
                    };
                    let rhs = match read_ir_value(&values, *rhs)? {
                        Value::Int(value) => value,
                        Value::Bool(_) => return Err(VmError::TypeMismatch),
                    };
                    Some(Value::Int(
                        lhs.checked_sub(rhs).ok_or(VmError::ArithmeticOverflow)?,
                    ))
                }
                InstructionKind::MulChecked { lhs, rhs } => {
                    let lhs = match read_ir_value(&values, *lhs)? {
                        Value::Int(value) => value,
                        Value::Bool(_) => return Err(VmError::TypeMismatch),
                    };
                    let rhs = match read_ir_value(&values, *rhs)? {
                        Value::Int(value) => value,
                        Value::Bool(_) => return Err(VmError::TypeMismatch),
                    };
                    Some(Value::Int(
                        lhs.checked_mul(rhs).ok_or(VmError::ArithmeticOverflow)?,
                    ))
                }
                InstructionKind::NegChecked { value } => {
                    let value = match read_ir_value(&values, *value)? {
                        Value::Int(value) => value,
                        Value::Bool(_) => return Err(VmError::TypeMismatch),
                    };
                    Some(Value::Int(
                        value.checked_neg().ok_or(VmError::ArithmeticOverflow)?,
                    ))
                }
                InstructionKind::EqI64 { lhs, rhs } => {
                    let lhs = read_ir_value(&values, *lhs)?;
                    let rhs = read_ir_value(&values, *rhs)?;
                    match (lhs, rhs) {
                        (Value::Int(lhs), Value::Int(rhs)) => Some(Value::Bool(lhs == rhs)),
                        _ => return Err(VmError::TypeMismatch),
                    }
                }
                InstructionKind::EqBool { lhs, rhs } => {
                    let lhs = read_ir_value(&values, *lhs)?;
                    let rhs = read_ir_value(&values, *rhs)?;
                    match (lhs, rhs) {
                        (Value::Bool(lhs), Value::Bool(rhs)) => Some(Value::Bool(lhs == rhs)),
                        _ => return Err(VmError::TypeMismatch),
                    }
                }
                InstructionKind::CompareI64 { op, lhs, rhs } => {
                    let lhs = match read_ir_value(&values, *lhs)? {
                        Value::Int(value) => value,
                        Value::Bool(_) => return Err(VmError::TypeMismatch),
                    };
                    let rhs = match read_ir_value(&values, *rhs)? {
                        Value::Int(value) => value,
                        Value::Bool(_) => return Err(VmError::TypeMismatch),
                    };
                    let result = match op {
                        crate::ir::IntCompare::Lt => lhs < rhs,
                        crate::ir::IntCompare::Le => lhs <= rhs,
                        crate::ir::IntCompare::Gt => lhs > rhs,
                        crate::ir::IntCompare::Ge => lhs >= rhs,
                    };
                    Some(Value::Bool(result))
                }
                InstructionKind::NotBool { value } => match read_ir_value(&values, *value)? {
                    Value::Bool(value) => Some(Value::Bool(!value)),
                    Value::Int(_) => return Err(VmError::TypeMismatch),
                },
            };
            values.insert(instruction.result, result);
        }

        charge_module_step(steps, max_steps)?;
        match block.terminator.as_ref().ok_or(VmError::InvalidModule)? {
            Terminator::Return { value } => {
                return match value {
                    Some(value) => read_ir_optional_value(&values, *value),
                    None => Ok(None),
                };
            }
            Terminator::Jump { target, args } => {
                incoming = args
                    .iter()
                    .map(|id| read_ir_value(&values, *id))
                    .collect::<Result<Vec<_>, _>>()?;
                block_id = *target;
            }
            Terminator::BranchBool {
                condition,
                then_target,
                then_args,
                else_target,
                else_args,
            } => {
                let condition = match read_ir_value(&values, *condition)? {
                    Value::Bool(value) => value,
                    Value::Int(_) => return Err(VmError::TypeMismatch),
                };
                let (target, target_args) = if condition {
                    (then_target, then_args)
                } else {
                    (else_target, else_args)
                };
                incoming = target_args
                    .iter()
                    .map(|id| read_ir_value(&values, *id))
                    .collect::<Result<Vec<_>, _>>()?;
                block_id = *target;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn run(code: &[Instruction]) -> Result<VmResult, VmError> {
        execute(code, 0, DEFAULT_MAX_STEPS)
    }

    #[test]
    fn evaluates_arithmetic_with_checked_i64_operations() {
        let result = run(&[
            Instruction::new(Opcode::ConstInt, 6),
            Instruction::new(Opcode::ConstInt, 7),
            Instruction::simple(Opcode::Mul),
            Instruction::new(Opcode::ConstInt, 2),
            Instruction::simple(Opcode::Add),
            Instruction::simple(Opcode::Halt),
        ])
        .unwrap();
        assert_eq!(result.value, Some(Value::Int(44)));
        assert_eq!(result.steps, 6);
        assert_eq!(result.max_stack_depth, 2);
    }

    #[test]
    fn loads_and_stores_local_slots() {
        let result = execute(
            &[
                Instruction::new(Opcode::ConstInt, 41),
                Instruction::new(Opcode::StoreLocal, 0),
                Instruction::new(Opcode::LoadLocal, 0),
                Instruction::new(Opcode::ConstInt, 1),
                Instruction::simple(Opcode::Add),
                Instruction::simple(Opcode::Halt),
            ],
            1,
            DEFAULT_MAX_STEPS,
        )
        .unwrap();
        assert_eq!(result.value, Some(Value::Int(42)));
    }

    #[test]
    fn executes_conditional_branch() {
        let result = run(&[
            Instruction::new(Opcode::ConstBool, 0),
            Instruction::new(Opcode::JumpIfFalse, 4),
            Instruction::new(Opcode::ConstInt, 10),
            Instruction::new(Opcode::Jump, 5),
            Instruction::new(Opcode::ConstInt, 20),
            Instruction::simple(Opcode::Halt),
        ])
        .unwrap();
        assert_eq!(result.value, Some(Value::Int(20)));
    }

    #[test]
    fn rejects_invalid_jumps_before_execution() {
        let result = run(&[
            Instruction::new(Opcode::Jump, 99),
            Instruction::simple(Opcode::Halt),
        ]);
        assert_eq!(result, Err(VmError::InvalidJumpTarget));
    }

    #[test]
    fn rejects_stack_and_local_errors() {
        assert_eq!(
            run(&[
                Instruction::simple(Opcode::Add),
                Instruction::simple(Opcode::Halt)
            ]),
            Err(VmError::StackUnderflow)
        );
        assert_eq!(
            execute(
                &[
                    Instruction::new(Opcode::LoadLocal, 0),
                    Instruction::simple(Opcode::Halt)
                ],
                1,
                DEFAULT_MAX_STEPS,
            ),
            Err(VmError::UninitializedLocal)
        );
        assert_eq!(
            execute(
                &[
                    Instruction::new(Opcode::LoadLocal, 2),
                    Instruction::simple(Opcode::Halt)
                ],
                1,
                DEFAULT_MAX_STEPS,
            ),
            Err(VmError::InvalidOperand)
        );
    }

    #[test]
    fn rejects_type_errors_division_by_zero_and_overflow() {
        assert_eq!(
            run(&[
                Instruction::new(Opcode::ConstInt, 1),
                Instruction::new(Opcode::ConstBool, 1),
                Instruction::simple(Opcode::Add),
                Instruction::simple(Opcode::Halt),
            ]),
            Err(VmError::TypeMismatch)
        );
        assert_eq!(
            run(&[
                Instruction::new(Opcode::ConstInt, 1),
                Instruction::new(Opcode::ConstInt, 0),
                Instruction::simple(Opcode::Div),
                Instruction::simple(Opcode::Halt),
            ]),
            Err(VmError::DivisionByZero)
        );
        assert_eq!(
            run(&[
                Instruction::new(Opcode::ConstInt, i64::MAX),
                Instruction::new(Opcode::ConstInt, 1),
                Instruction::simple(Opcode::Add),
                Instruction::simple(Opcode::Halt),
            ]),
            Err(VmError::ArithmeticOverflow)
        );
    }

    #[test]
    fn enforces_execution_budget() {
        assert_eq!(
            run(&[
                Instruction::new(Opcode::Jump, 0),
                Instruction::simple(Opcode::Halt),
            ]),
            Err(VmError::StepLimitExceeded)
        );
        assert_eq!(
            execute(&[Instruction::simple(Opcode::Halt)], 0, 0),
            Err(VmError::StepLimitExceeded)
        );
    }

    #[test]
    fn executes_with_initialized_function_arguments() {
        let code = [
            Instruction::new(Opcode::LoadLocal, 0),
            Instruction::new(Opcode::LoadLocal, 1),
            Instruction::simple(Opcode::Add),
            Instruction::simple(Opcode::Halt),
        ];
        let result = execute_with_args(
            &code,
            2,
            &[Value::Int(19), Value::Int(23)],
            DEFAULT_MAX_STEPS,
        )
        .unwrap();
        assert_eq!(result.value, Some(Value::Int(42)));
        assert_eq!(
            execute_with_args(&code, 2, &[Value::Int(19)], DEFAULT_MAX_STEPS),
            Err(VmError::InvalidArgumentCount)
        );
    }

    #[test]
    fn requires_explicit_halt() {
        assert_eq!(
            run(&[Instruction::new(Opcode::ConstInt, 1)]),
            Err(VmError::MissingHalt)
        );
    }

    fn direct_call_module(lhs: i64, rhs: i64) -> crate::ir::Module {
        use crate::ir::{
            BasicBlock, BlockId, Function, FunctionId, FunctionSignature,
            Instruction as IrInstruction, InstructionKind, Terminator, ValueId, ValueType,
        };

        let signature = FunctionSignature {
            params: vec![ValueType::I64, ValueType::I64],
            result_type: ValueType::I64,
        };
        let caller = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![
                    IrInstruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstI64(lhs),
                    },
                    IrInstruction {
                        result: ValueId(1),
                        kind: InstructionKind::ConstI64(rhs),
                    },
                    IrInstruction {
                        result: ValueId(2),
                        kind: InstructionKind::Call {
                            function: FunctionId(1),
                            args: vec![ValueId(0), ValueId(1)],
                            signature,
                        },
                    },
                ],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(2)),
                }),
            }],
        };
        let callee = Function {
            params: vec![ValueType::I64, ValueType::I64],
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![
                    IrInstruction {
                        result: ValueId(0),
                        kind: InstructionKind::FunctionParam { index: 0 },
                    },
                    IrInstruction {
                        result: ValueId(1),
                        kind: InstructionKind::FunctionParam { index: 1 },
                    },
                    IrInstruction {
                        result: ValueId(2),
                        kind: InstructionKind::AddChecked {
                            lhs: ValueId(0),
                            rhs: ValueId(1),
                        },
                    },
                ],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(2)),
                }),
            }],
        };
        crate::ir::Module {
            functions: vec![caller, callee],
        }
    }

    #[test]
    fn executes_verified_direct_call_module() {
        let module = direct_call_module(40, 2);
        let result = execute_module(&module, crate::ir::FunctionId(0), &[], DEFAULT_MAX_STEPS)
            .expect("module execution should succeed");
        assert_eq!(result.value, Some(Value::Int(42)));
    }

    #[test]
    fn propagates_checked_overflow_from_called_function() {
        let module = direct_call_module(i64::MAX, 1);
        assert_eq!(
            execute_module(&module, crate::ir::FunctionId(0), &[], DEFAULT_MAX_STEPS,),
            Err(VmError::ArithmeticOverflow)
        );
    }

    #[test]
    fn executes_direct_call_after_cfg_block_parameter_transfer() {
        use crate::ir::{
            BasicBlock, BlockId, Function, FunctionId, FunctionSignature,
            Instruction as IrInstruction, InstructionKind, Terminator, ValueId, ValueType,
        };

        let signature = FunctionSignature {
            params: vec![ValueType::I64, ValueType::I64],
            result_type: ValueType::I64,
        };
        let caller = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![
                BasicBlock {
                    id: BlockId(0),
                    params: Vec::new(),
                    instructions: vec![
                        IrInstruction {
                            result: ValueId(0),
                            kind: InstructionKind::ConstBool(true),
                        },
                        IrInstruction {
                            result: ValueId(1),
                            kind: InstructionKind::ConstI64(40),
                        },
                        IrInstruction {
                            result: ValueId(2),
                            kind: InstructionKind::ConstI64(2),
                        },
                    ],
                    terminator: Some(Terminator::BranchBool {
                        condition: ValueId(0),
                        then_target: BlockId(1),
                        then_args: vec![ValueId(1), ValueId(2)],
                        else_target: BlockId(2),
                        else_args: vec![ValueId(1), ValueId(2)],
                    }),
                },
                BasicBlock {
                    id: BlockId(1),
                    params: vec![
                        crate::ir::BlockParam {
                            value: ValueId(3),
                            ty: ValueType::I64,
                        },
                        crate::ir::BlockParam {
                            value: ValueId(4),
                            ty: ValueType::I64,
                        },
                    ],
                    instructions: vec![IrInstruction {
                        result: ValueId(5),
                        kind: InstructionKind::Call {
                            function: FunctionId(1),
                            args: vec![ValueId(3), ValueId(4)],
                            signature,
                        },
                    }],
                    terminator: Some(Terminator::Return {
                        value: Some(ValueId(5)),
                    }),
                },
                BasicBlock {
                    id: BlockId(2),
                    params: vec![
                        crate::ir::BlockParam {
                            value: ValueId(6),
                            ty: ValueType::I64,
                        },
                        crate::ir::BlockParam {
                            value: ValueId(7),
                            ty: ValueType::I64,
                        },
                    ],
                    instructions: Vec::new(),
                    terminator: Some(Terminator::Return {
                        value: Some(ValueId(6)),
                    }),
                },
            ],
        };
        let callee = Function {
            params: vec![ValueType::I64, ValueType::I64],
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![
                    IrInstruction {
                        result: ValueId(0),
                        kind: InstructionKind::FunctionParam { index: 0 },
                    },
                    IrInstruction {
                        result: ValueId(1),
                        kind: InstructionKind::FunctionParam { index: 1 },
                    },
                    IrInstruction {
                        result: ValueId(2),
                        kind: InstructionKind::AddChecked {
                            lhs: ValueId(0),
                            rhs: ValueId(1),
                        },
                    },
                ],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(2)),
                }),
            }],
        };
        let module = crate::ir::Module {
            functions: vec![caller, callee],
        };

        assert_eq!(module.verify(), Ok(()));
        assert_eq!(
            execute_module(&module, FunctionId(0), &[], DEFAULT_MAX_STEPS)
                .unwrap()
                .value,
            Some(Value::Int(42))
        );
    }

    #[test]
    fn enforces_module_step_and_call_depth_limits() {
        let module = direct_call_module(40, 2);
        assert_eq!(
            execute_module(&module, crate::ir::FunctionId(0), &[], 0),
            Err(VmError::StepLimitExceeded)
        );

        let signature = crate::ir::FunctionSignature {
            params: Vec::new(),
            result_type: crate::ir::ValueType::I64,
        };
        let mut functions = Vec::new();
        for index in 0..=MAX_MODULE_CALL_DEPTH {
            let instruction = if index == MAX_MODULE_CALL_DEPTH {
                crate::ir::Instruction {
                    result: crate::ir::ValueId(0),
                    kind: crate::ir::InstructionKind::ConstI64(42),
                }
            } else {
                crate::ir::Instruction {
                    result: crate::ir::ValueId(0),
                    kind: crate::ir::InstructionKind::Call {
                        function: crate::ir::FunctionId((index + 1) as u32),
                        args: Vec::new(),
                        signature: signature.clone(),
                    },
                }
            };
            functions.push(crate::ir::Function {
                params: Vec::new(),
                entry: crate::ir::BlockId(0),
                result_type: crate::ir::ValueType::I64,
                blocks: vec![crate::ir::BasicBlock {
                    id: crate::ir::BlockId(0),
                    params: Vec::new(),
                    instructions: vec![instruction],
                    terminator: Some(crate::ir::Terminator::Return {
                        value: Some(crate::ir::ValueId(0)),
                    }),
                }],
            });
        }
        let deep_module = crate::ir::Module { functions };
        assert_eq!(deep_module.verify(), Ok(()));
        assert_eq!(
            execute_module(
                &deep_module,
                crate::ir::FunctionId(0),
                &[],
                DEFAULT_MAX_STEPS,
            ),
            Err(VmError::CallDepthExceeded)
        );
    }

    #[test]
    fn executes_bool_and_unit_direct_calls() {
        use crate::ir::{
            BasicBlock, BlockId, Function, FunctionId, FunctionSignature,
            Instruction as IrInstruction, InstructionKind, Terminator, ValueId, ValueType,
        };

        let bool_signature = FunctionSignature {
            params: vec![ValueType::Bool],
            result_type: ValueType::Bool,
        };
        let bool_caller = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::Bool,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![
                    IrInstruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstBool(true),
                    },
                    IrInstruction {
                        result: ValueId(1),
                        kind: InstructionKind::Call {
                            function: FunctionId(1),
                            args: vec![ValueId(0)],
                            signature: bool_signature,
                        },
                    },
                ],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(1)),
                }),
            }],
        };
        let bool_callee = Function {
            params: vec![ValueType::Bool],
            entry: BlockId(0),
            result_type: ValueType::Bool,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![IrInstruction {
                    result: ValueId(0),
                    kind: InstructionKind::FunctionParam { index: 0 },
                }],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(0)),
                }),
            }],
        };
        let bool_module = crate::ir::Module {
            functions: vec![bool_caller, bool_callee],
        };
        assert_eq!(
            execute_module(&bool_module, FunctionId(0), &[], DEFAULT_MAX_STEPS)
                .unwrap()
                .value,
            Some(Value::Bool(true))
        );

        let unit_signature = FunctionSignature {
            params: Vec::new(),
            result_type: ValueType::Unit,
        };
        let unit_caller = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![
                    IrInstruction {
                        result: ValueId(0),
                        kind: InstructionKind::Call {
                            function: FunctionId(1),
                            args: Vec::new(),
                            signature: unit_signature,
                        },
                    },
                    IrInstruction {
                        result: ValueId(1),
                        kind: InstructionKind::ConstI64(40),
                    },
                    IrInstruction {
                        result: ValueId(2),
                        kind: InstructionKind::ConstI64(2),
                    },
                    IrInstruction {
                        result: ValueId(3),
                        kind: InstructionKind::AddChecked {
                            lhs: ValueId(1),
                            rhs: ValueId(2),
                        },
                    },
                ],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(3)),
                }),
            }],
        };
        let unit_callee = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::Unit,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: Vec::new(),
                terminator: Some(Terminator::Return { value: None }),
            }],
        };
        let unit_module = crate::ir::Module {
            functions: vec![unit_caller, unit_callee],
        };
        assert_eq!(
            execute_module(&unit_module, FunctionId(0), &[], DEFAULT_MAX_STEPS)
                .unwrap()
                .value,
            Some(Value::Int(42))
        );
    }
}
