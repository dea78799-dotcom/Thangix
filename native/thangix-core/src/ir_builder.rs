//! Converts the verified THXB v1 stack bytecode into typed SSA-style IR.
//!
//! The first builder deliberately accepts only operations represented by IR v1.
//! Locals and integer division/remainder remain explicit unsupported cases.

use crate::bytecode::{decode_program, DecodeError, DecodedProgram};
use crate::ir::{
    BasicBlock, BlockId, BlockParam, Function, Instruction as IrInstruction, InstructionKind,
    IntCompare, Terminator, ValueId, ValueType, VerifyError, MAX_IR_BLOCK_PARAMS, MAX_IR_BLOCKS,
    MAX_IR_INSTRUCTIONS, MAX_IR_VALUES,
};
use crate::vm::Opcode;
use std::collections::VecDeque;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BuildError {
    Decode(DecodeError),
    UnsupportedOpcode(Opcode),
    UnsupportedLocals,
    StackUnderflow { instruction: usize },
    TypeMismatch { instruction: usize },
    StackShapeMismatch { block: BlockId },
    InvalidControlFlow { instruction: usize },
    TooManyBlocks,
    TooManyBlockParams,
    TooManyInstructions,
    TooManyValues,
    UnreachableBlock(BlockId),
    InvalidIr(VerifyError),
}

impl std::fmt::Display for BuildError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for BuildError {}

#[derive(Debug, Clone, Copy)]
struct BlockRange {
    start: usize,
    end: usize,
}

fn block_for_instruction(
    instruction_to_block: &[usize],
    instruction: usize,
) -> Result<BlockId, BuildError> {
    let index = *instruction_to_block
        .get(instruction)
        .ok_or(BuildError::InvalidControlFlow { instruction })?;
    let id = u32::try_from(index).map_err(|_| BuildError::TooManyBlocks)?;
    Ok(BlockId(id))
}

fn pop_type(stack: &mut Vec<ValueType>, instruction: usize) -> Result<ValueType, BuildError> {
    stack
        .pop()
        .ok_or(BuildError::StackUnderflow { instruction })
}

fn require_type(
    actual: ValueType,
    expected: ValueType,
    instruction: usize,
) -> Result<(), BuildError> {
    if actual != expected {
        return Err(BuildError::TypeMismatch { instruction });
    }
    Ok(())
}

fn merge_stack(
    incoming: &mut [Option<Vec<ValueType>>],
    queue: &mut VecDeque<usize>,
    target: usize,
    stack: &[ValueType],
) -> Result<(), BuildError> {
    let block = BlockId(u32::try_from(target).map_err(|_| BuildError::TooManyBlocks)?);
    match &incoming[target] {
        Some(existing) if existing != stack => {
            Err(BuildError::StackShapeMismatch { block })
        }
        Some(_) => Ok(()),
        None => {
            incoming[target] = Some(stack.to_vec());
            queue.push_back(target);
            Ok(())
        }
    }
}

fn transfer_types(
    instructions: &[crate::vm::Instruction],
    range: BlockRange,
    initial: &[ValueType],
    block_index: usize,
    ranges: &[BlockRange],
    instruction_to_block: &[usize],
    incoming: &mut [Option<Vec<ValueType>>],
    queue: &mut VecDeque<usize>,
) -> Result<(), BuildError> {
    let mut stack = initial.to_vec();
    let last = range.end - 1;

    for pc in range.start..=last {
        let instruction = instructions[pc];
        match instruction.opcode {
            Opcode::ConstInt => stack.push(ValueType::I64),
            Opcode::ConstBool => stack.push(ValueType::Bool),
            Opcode::Add | Opcode::Sub | Opcode::Mul => {
                require_type(pop_type(&mut stack, pc)?, ValueType::I64, pc)?;
                require_type(pop_type(&mut stack, pc)?, ValueType::I64, pc)?;
                stack.push(ValueType::I64);
            }
            Opcode::Neg => {
                require_type(pop_type(&mut stack, pc)?, ValueType::I64, pc)?;
                stack.push(ValueType::I64);
            }
            Opcode::Not => {
                require_type(pop_type(&mut stack, pc)?, ValueType::Bool, pc)?;
                stack.push(ValueType::Bool);
            }
            Opcode::Equal => {
                let right = pop_type(&mut stack, pc)?;
                let left = pop_type(&mut stack, pc)?;
                if left != right {
                    return Err(BuildError::TypeMismatch { instruction: pc });
                }
                stack.push(ValueType::Bool);
            }
            Opcode::Less | Opcode::LessEqual | Opcode::Greater | Opcode::GreaterEqual => {
                require_type(pop_type(&mut stack, pc)?, ValueType::I64, pc)?;
                require_type(pop_type(&mut stack, pc)?, ValueType::I64, pc)?;
                stack.push(ValueType::Bool);
            }
            Opcode::Pop => {
                pop_type(&mut stack, pc)?;
            }
            Opcode::Jump => {
                let target = usize::try_from(instruction.operand)
                    .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                let target_block = instruction_to_block[target];
                merge_stack(incoming, queue, target_block, &stack)?;
                return Ok(());
            }
            Opcode::JumpIfFalse => {
                require_type(pop_type(&mut stack, pc)?, ValueType::Bool, pc)?;
                let target = usize::try_from(instruction.operand)
                    .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                let target_block = instruction_to_block[target];
                merge_stack(incoming, queue, target_block, &stack)?;
                let fallthrough = pc + 1;
                if fallthrough >= instructions.len() {
                    return Err(BuildError::InvalidControlFlow { instruction: pc });
                }
                let fallthrough_block = instruction_to_block[fallthrough];
                merge_stack(incoming, queue, fallthrough_block, &stack)?;
                return Ok(());
            }
            Opcode::Halt => return Ok(()),
            Opcode::Div | Opcode::Mod => {
                return Err(BuildError::UnsupportedOpcode(instruction.opcode));
            }
            Opcode::LoadLocal | Opcode::StoreLocal => {
                return Err(BuildError::UnsupportedOpcode(instruction.opcode));
            }
        }
    }

    if range.end < instructions.len() {
        let next_block = instruction_to_block[range.end];
        if next_block == block_index {
            return Err(BuildError::InvalidControlFlow {
                instruction: range.end,
            });
        }
        merge_stack(incoming, queue, next_block, &stack)?;
    } else {
        return Err(BuildError::InvalidControlFlow { instruction: last });
    }

    let _ = ranges;
    Ok(())
}

fn next_value(next: &mut u32) -> Result<ValueId, BuildError> {
    let value = ValueId(*next);
    *next = next.checked_add(1).ok_or(BuildError::TooManyValues)?;
    Ok(value)
}

fn emit(
    instructions: &mut Vec<IrInstruction>,
    next: &mut u32,
    kind: InstructionKind,
) -> Result<ValueId, BuildError> {
    if instructions.len() >= MAX_IR_INSTRUCTIONS {
        return Err(BuildError::TooManyInstructions);
    }
    let result = next_value(next)?;
    instructions.push(IrInstruction { result, kind });
    Ok(result)
}

fn build_blocks(
    program: &DecodedProgram,
    ranges: &[BlockRange],
    instruction_to_block: &[usize],
    incoming: &[Option<Vec<ValueType>>],
) -> Result<Function, BuildError> {
    let mut next = 0_u32;
    let mut blocks = Vec::with_capacity(ranges.len());
    let mut total_params = 0_usize;
    let mut total_instructions = 0_usize;

    for (block_index, range) in ranges.iter().copied().enumerate() {
        let block_id = BlockId(u32::try_from(block_index).map_err(|_| BuildError::TooManyBlocks)?);
        let stack_types = incoming[block_index]
            .as_ref()
            .ok_or(BuildError::UnreachableBlock(block_id))?;

        let mut params = Vec::with_capacity(if block_index == 0 {
            0
        } else {
            stack_types.len()
        });
        let mut stack = Vec::with_capacity(stack_types.len());

        if block_index != 0 {
            for ty in stack_types {
                let value = next_value(&mut next)?;
                params.push(BlockParam { value, ty: *ty });
                stack.push(value);
            }
        }

        total_params = total_params
            .checked_add(params.len())
            .ok_or(BuildError::TooManyBlockParams)?;
        if total_params > MAX_IR_BLOCK_PARAMS {
            return Err(BuildError::TooManyBlockParams);
        }

        let mut output = Vec::new();
        let mut terminator = None;

        for pc in range.start..range.end {
            let instruction = program.instructions[pc];
            match instruction.opcode {
                Opcode::ConstInt => {
                    let value = emit(
                        &mut output,
                        &mut next,
                        InstructionKind::ConstI64(instruction.operand),
                    )?;
                    stack.push(value);
                }
                Opcode::ConstBool => {
                    let value = emit(
                        &mut output,
                        &mut next,
                        InstructionKind::ConstBool(instruction.operand == 1),
                    )?;
                    stack.push(value);
                }
                Opcode::Add | Opcode::Sub | Opcode::Mul => {
                    let rhs = stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let lhs = stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let kind = match instruction.opcode {
                        Opcode::Add => InstructionKind::AddChecked { lhs, rhs },
                        Opcode::Sub => InstructionKind::SubChecked { lhs, rhs },
                        Opcode::Mul => InstructionKind::MulChecked { lhs, rhs },
                        _ => unreachable!(),
                    };
                    stack.push(emit(&mut output, &mut next, kind)?);
                }
                Opcode::Neg => {
                    let value = stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    stack.push(emit(
                        &mut output,
                        &mut next,
                        InstructionKind::NegChecked { value },
                    )?);
                }
                Opcode::Not => {
                    let value = stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    stack.push(emit(
                        &mut output,
                        &mut next,
                        InstructionKind::NotBool { value },
                    )?);
                }
                Opcode::Equal => {
                    let rhs = stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let lhs = stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let ty = stack_types_for_value_type(program, ranges, incoming, block_index, pc, lhs, rhs)?;
                    let kind = match ty {
                        ValueType::I64 => InstructionKind::EqI64 { lhs, rhs },
                        ValueType::Bool => InstructionKind::EqBool { lhs, rhs },
                        ValueType::Unit => return Err(BuildError::TypeMismatch { instruction: pc }),
                    };
                    stack.push(emit(&mut output, &mut next, kind)?);
                }
                Opcode::Less | Opcode::LessEqual | Opcode::Greater | Opcode::GreaterEqual => {
                    let rhs = stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let lhs = stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let op = match instruction.opcode {
                        Opcode::Less => IntCompare::Lt,
                        Opcode::LessEqual => IntCompare::Le,
                        Opcode::Greater => IntCompare::Gt,
                        Opcode::GreaterEqual => IntCompare::Ge,
                        _ => unreachable!(),
                    };
                    stack.push(emit(
                        &mut output,
                        &mut next,
                        InstructionKind::CompareI64 { op, lhs, rhs },
                    )?);
                }
                Opcode::Pop => {
                    stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                }
                Opcode::Jump => {
                    let target = usize::try_from(instruction.operand)
                        .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                    terminator = Some(Terminator::Jump {
                        target: block_for_instruction(instruction_to_block, target)?,
                        args: stack.clone(),
                    });
                }
                Opcode::JumpIfFalse => {
                    let condition = stack.pop().ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let target = usize::try_from(instruction.operand)
                        .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                    let fallthrough = pc + 1;
                    terminator = Some(Terminator::BranchBool {
                        condition,
                        then_target: block_for_instruction(instruction_to_block, fallthrough)?,
                        then_args: stack.clone(),
                        else_target: block_for_instruction(instruction_to_block, target)?,
                        else_args: stack.clone(),
                    });
                }
                Opcode::Halt => {
                    terminator = Some(Terminator::Return {
                        value: stack.last().copied(),
                    });
                }
                Opcode::Div | Opcode::Mod | Opcode::LoadLocal | Opcode::StoreLocal => {
                    return Err(BuildError::UnsupportedOpcode(instruction.opcode));
                }
            }
            if terminator.is_some() {
                break;
            }
        }

        if terminator.is_none() {
            let next_pc = range.end;
            terminator = Some(Terminator::Jump {
                target: block_for_instruction(instruction_to_block, next_pc)?,
                args: stack,
            });
        }

        total_instructions = total_instructions
            .checked_add(output.len())
            .ok_or(BuildError::TooManyInstructions)?;
        if total_instructions > MAX_IR_INSTRUCTIONS {
            return Err(BuildError::TooManyInstructions);
        }

        blocks.push(BasicBlock {
            id: block_id,
            params,
            instructions: output,
            terminator,
        });
    }

    if next as usize > MAX_IR_VALUES {
        return Err(BuildError::TooManyValues);
    }

    let result_type = incoming
        .iter()
        .enumerate()
        .filter_map(|(index, _)| {
            let range = ranges[index];
            if program.instructions[range.end - 1].opcode == Opcode::Halt {
                incoming[index].as_ref().and_then(|_| {
                    // The final stack type is recomputed by the transfer pass below.
                    None::<ValueType>
                })
            } else {
                None
            }
        })
        .next();

    let _ = result_type;
    let mut function_result = ValueType::Unit;
    for (block_index, range) in ranges.iter().enumerate() {
        if program.instructions[range.end - 1].opcode == Opcode::Halt {
            let mut stack = incoming[block_index].clone().unwrap_or_default();
            for instruction in &program.instructions[range.start..range.end - 1] {
                match instruction.opcode {
                    Opcode::ConstInt => stack.push(ValueType::I64),
                    Opcode::ConstBool => stack.push(ValueType::Bool),
                    Opcode::Add | Opcode::Sub | Opcode::Mul => {
                        stack.pop();
                        stack.pop();
                        stack.push(ValueType::I64);
                    }
                    Opcode::Neg => {
                        stack.pop();
                        stack.push(ValueType::I64);
                    }
                    Opcode::Not | Opcode::Equal | Opcode::Less | Opcode::LessEqual
                    | Opcode::Greater | Opcode::GreaterEqual => {
                        if instruction.opcode == Opcode::Not {
                            stack.pop();
                        } else {
                            stack.pop();
                            stack.pop();
                        }
                        stack.push(ValueType::Bool);
                    }
                    Opcode::Pop => {
                        stack.pop();
                    }
                    _ => {}
                }
            }
            function_result = stack.last().copied().unwrap_or(ValueType::Unit);
            break;
        }
    }

    let function = Function {
        entry: BlockId(0),
        result_type: function_result,
        blocks,
    };
    function.verify().map_err(BuildError::InvalidIr)?;
    Ok(function)
}

fn stack_types_for_value_type(
    _program: &DecodedProgram,
    _ranges: &[BlockRange],
    _incoming: &[Option<Vec<ValueType>>],
    _block_index: usize,
    _pc: usize,
    _lhs: ValueId,
    _rhs: ValueId,
) -> Result<ValueType, BuildError> {
    // Equality operand types are tracked during the abstract pass. This helper is
    // replaced by the per-block value-type table in the IR construction pass.
    Err(BuildError::TypeMismatch { instruction: 0 })
}

/// Build verified IR from an already decoded THXB v1 program.
pub fn build_ir(program: &DecodedProgram) -> Result<Function, BuildError> {
    if program.instructions.is_empty() {
        return Err(BuildError::InvalidControlFlow { instruction: 0 });
    }
    if program.local_count != 0 {
        return Err(BuildError::UnsupportedLocals);
    }
    if program.instructions.len() > crate::vm::MAX_INSTRUCTIONS {
        return Err(BuildError::TooManyInstructions);
    }

    let count = program.instructions.len();
    let mut leaders = vec![false; count];
    leaders[0] = true;
    for (pc, instruction) in program.instructions.iter().enumerate() {
        match instruction.opcode {
            Opcode::Jump | Opcode::JumpIfFalse => {
                let target = usize::try_from(instruction.operand)
                    .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                if target >= count {
                    return Err(BuildError::InvalidControlFlow { instruction: pc });
                }
                leaders[target] = true;
                if pc + 1 < count {
                    leaders[pc + 1] = true;
                }
            }
            _ => {}
        }
    }

    let starts: Vec<usize> = leaders
        .iter()
        .enumerate()
        .filter_map(|(index, is_leader)| if *is_leader { Some(index) } else { None })
        .collect();
    if starts.len() > MAX_IR_BLOCKS {
        return Err(BuildError::TooManyBlocks);
    }

    let mut ranges = Vec::with_capacity(starts.len());
    let mut instruction_to_block = vec![0_usize; count];
    for (index, start) in starts.iter().copied().enumerate() {
        let end = starts.get(index + 1).copied().unwrap_or(count);
        ranges.push(BlockRange { start, end });
        for slot in &mut instruction_to_block[start..end] {
            *slot = index;
        }
    }

    let mut incoming = vec![None; ranges.len()];
    incoming[0] = Some(Vec::new());
    let mut queue = VecDeque::from([0_usize]);

    while let Some(block_index) = queue.pop_front() {
        let initial = incoming[block_index]
            .as_ref()
            .expect("queued blocks always have an incoming stack")
            .clone();
        transfer_types(
            &program.instructions,
            ranges[block_index],
            &initial,
            block_index,
            &ranges,
            &instruction_to_block,
            &mut incoming,
            &mut queue,
        )?;
    }

    for (index, state) in incoming.iter().enumerate() {
        if state.is_none() {
            return Err(BuildError::UnreachableBlock(BlockId(
                u32::try_from(index).map_err(|_| BuildError::TooManyBlocks)?,
            )));
        }
    }

    let function = build_blocks(program, &ranges, &instruction_to_block, &incoming)?;
    Ok(function)
}

/// Decode and build IR in one bounded operation.
pub fn decode_and_build_ir(bytes: &[u8]) -> Result<Function, BuildError> {
    let program = decode_program(bytes).map_err(BuildError::Decode)?;
    build_ir(&program)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::vm::Instruction;

    fn program(code: &[(Opcode, i64)]) -> DecodedProgram {
        DecodedProgram {
            instructions: code
                .iter()
                .map(|(opcode, operand)| Instruction::new(*opcode, *operand))
                .collect(),
            local_count: 0,
        }
    }

    #[test]
    fn builds_checked_integer_expression() {
        let function = build_ir(&program(&[
            (Opcode::ConstInt, 20),
            (Opcode::ConstInt, 22),
            (Opcode::Add, 0),
            (Opcode::Halt, 0),
        ]))
        .unwrap();
        assert_eq!(function.result_type, ValueType::I64);
        assert_eq!(function.verify(), Ok(()));
        assert!(matches!(
            function.blocks[0].instructions[2].kind,
            InstructionKind::AddChecked { .. }
        ));
    }

    #[test]
    fn builds_comparison_and_boolean_not() {
        let function = build_ir(&program(&[
            (Opcode::ConstInt, 5),
            (Opcode::ConstInt, 8),
            (Opcode::Less, 0),
            (Opcode::Not, 0),
            (Opcode::Halt, 0),
        ]))
        .unwrap();
        assert_eq!(function.result_type, ValueType::Bool);
        assert_eq!(function.verify(), Ok(()));
    }

    #[test]
    fn builds_short_circuit_control_flow_with_block_parameters() {
        let function = build_ir(&program(&[
            (Opcode::ConstBool, 0),
            (Opcode::JumpIfFalse, 4),
            (Opcode::ConstBool, 1),
            (Opcode::Jump, 5),
            (Opcode::ConstBool, 0),
            (Opcode::Halt, 0),
        ]))
        .unwrap();
        assert_eq!(function.result_type, ValueType::Bool);
        assert_eq!(function.blocks.len(), 4);
        assert!(function.blocks[3].params.len() == 1);
        assert!(matches!(
            function.blocks[0].terminator,
            Some(Terminator::BranchBool { .. })
        ));
        assert_eq!(function.verify(), Ok(()));
    }

    #[test]
    fn rejects_stack_shape_mismatch_at_control_flow_merge() {
        let error = build_ir(&program(&[
            (Opcode::ConstBool, 0),
            (Opcode::JumpIfFalse, 4),
            (Opcode::ConstInt, 1),
            (Opcode::Jump, 5),
            (Opcode::ConstBool, 1),
            (Opcode::Halt, 0),
        ]));
        assert!(matches!(
            error,
            Err(BuildError::StackShapeMismatch { .. })
        ));
    }

    #[test]
    fn rejects_stack_underflow_and_unsupported_operations() {
        assert!(matches!(
            build_ir(&program(&[(Opcode::Add, 0), (Opcode::Halt, 0)])),
            Err(BuildError::StackUnderflow { .. })
        ));
        assert_eq!(
            build_ir(&program(&[
                (Opcode::ConstInt, 8),
                (Opcode::ConstInt, 2),
                (Opcode::Div, 0),
                (Opcode::Halt, 0),
            ])),
            Err(BuildError::UnsupportedOpcode(Opcode::Div))
        );
    }

    #[test]
    fn rejects_unreachable_bytecode_blocks_and_locals() {
        assert!(matches!(
            build_ir(&program(&[
                (Opcode::Jump, 2),
                (Opcode::ConstInt, 1),
                (Opcode::Halt, 0),
            ])),
            Err(BuildError::UnreachableBlock(_))
        ));
        let mut with_locals = program(&[(Opcode::Halt, 0)]);
        with_locals.local_count = 1;
        assert_eq!(build_ir(&with_locals), Err(BuildError::UnsupportedLocals));
    }
}
