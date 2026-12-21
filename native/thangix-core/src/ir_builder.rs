//! Converts verified THXB v1 stack bytecode into typed SSA-style IR.
//!
//! Read-only parameter slots and straight-line mutable local slots are supported.
//! Mutable locals across control-flow edges and integer division/remainder remain unsupported.

use crate::bytecode::{decode_program, DecodeError, DecodedProgram};
use crate::ir::{
    BasicBlock, BlockId, BlockParam, Function, Instruction as IrInstruction, InstructionKind,
    IntCompare, Terminator, ValueId, ValueType, VerifyError, MAX_IR_BLOCKS, MAX_IR_BLOCK_PARAMS,
    MAX_IR_INSTRUCTIONS, MAX_IR_VALUES,
};
use crate::vm::{Instruction, Opcode, MAX_INSTRUCTIONS, MAX_LOCALS, MAX_STACK};
use std::collections::{HashMap, VecDeque};

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BuildError {
    Decode(DecodeError),
    UnsupportedOpcode(Opcode),
    UnsupportedLocals,
    UninitializedLocal { instruction: usize, local: usize },
    UnsupportedLocalControlFlow,
    FunctionParameterCountMismatch { expected: usize, actual: usize },
    UnsupportedFunctionParameterType { index: usize },
    TooManyFunctionParams,
    TooManyLocals,
    TooManyLocalStateSlots,
    StackUnderflow { instruction: usize },
    TypeMismatch { instruction: usize },
    StackShapeMismatch { block: BlockId },
    InvalidControlFlow { instruction: usize },
    InvalidOperand { instruction: usize },
    StackLimitExceeded { instruction: usize },
    TooManyBlocks,
    TooManyBlockParams,
    TooManyInstructions,
    TooManyValues,
    UnreachableBlock(BlockId),
    InconsistentReturnType,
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

struct TransferContext<'a> {
    function_params: &'a [ValueType],
    instruction_to_block: &'a [usize],
}

fn block_for_instruction(
    instruction_to_block: &[usize],
    instruction: usize,
) -> Result<BlockId, BuildError> {
    let index = *instruction_to_block
        .get(instruction)
        .ok_or(BuildError::InvalidControlFlow { instruction })?;
    Ok(BlockId(
        u32::try_from(index).map_err(|_| BuildError::TooManyBlocks)?,
    ))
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
    if actual == expected {
        Ok(())
    } else {
        Err(BuildError::TypeMismatch { instruction })
    }
}

fn merge_stack(
    incoming: &mut [Option<Vec<ValueType>>],
    queue: &mut VecDeque<usize>,
    target: usize,
    stack: &[ValueType],
    total_params: &mut usize,
) -> Result<(), BuildError> {
    let block = BlockId(u32::try_from(target).map_err(|_| BuildError::TooManyBlocks)?);
    if target == 0 && !stack.is_empty() {
        return Err(BuildError::StackShapeMismatch { block });
    }
    match &incoming[target] {
        Some(existing) if existing != stack => Err(BuildError::StackShapeMismatch { block }),
        Some(_) => Ok(()),
        None => {
            if target != 0 {
                *total_params = total_params
                    .checked_add(stack.len())
                    .ok_or(BuildError::TooManyBlockParams)?;
                if *total_params > MAX_IR_BLOCK_PARAMS {
                    return Err(BuildError::TooManyBlockParams);
                }
            }
            incoming[target] = Some(stack.to_vec());
            queue.push_back(target);
            Ok(())
        }
    }
}

fn transfer_types(
    code: &[Instruction],
    range: BlockRange,
    initial: &[ValueType],
    context: &TransferContext<'_>,
    incoming: &mut [Option<Vec<ValueType>>],
    queue: &mut VecDeque<usize>,
    total_params: &mut usize,
) -> Result<(), BuildError> {
    let mut stack = initial.to_vec();
    let last = range.end - 1;

    for (pc, instruction) in code
        .iter()
        .copied()
        .enumerate()
        .take(range.end)
        .skip(range.start)
    {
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
                merge_stack(
                    incoming,
                    queue,
                    context.instruction_to_block[target],
                    &stack,
                    total_params,
                )?;
                return Ok(());
            }
            Opcode::JumpIfFalse => {
                require_type(pop_type(&mut stack, pc)?, ValueType::Bool, pc)?;
                let target = usize::try_from(instruction.operand)
                    .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                merge_stack(
                    incoming,
                    queue,
                    context.instruction_to_block[target],
                    &stack,
                    total_params,
                )?;
                let fallthrough = pc + 1;
                if fallthrough >= code.len() {
                    return Err(BuildError::InvalidControlFlow { instruction: pc });
                }
                merge_stack(
                    incoming,
                    queue,
                    context.instruction_to_block[fallthrough],
                    &stack,
                    total_params,
                )?;
                return Ok(());
            }
            Opcode::LoadLocal => {
                let index = usize::try_from(instruction.operand)
                    .map_err(|_| BuildError::InvalidOperand { instruction: pc })?;
                let ty = *context
                    .function_params
                    .get(index)
                    .ok_or(BuildError::InvalidOperand { instruction: pc })?;
                stack.push(ty);
            }
            Opcode::Halt => return Ok(()),
            Opcode::Div | Opcode::Mod | Opcode::StoreLocal => {
                return Err(BuildError::UnsupportedOpcode(instruction.opcode));
            }
        }
        if stack.len() > MAX_STACK {
            return Err(BuildError::StackLimitExceeded { instruction: pc });
        }
    }

    if range.end >= code.len() {
        return Err(BuildError::InvalidControlFlow { instruction: last });
    }
    merge_stack(
        incoming,
        queue,
        context.instruction_to_block[range.end],
        &stack,
        total_params,
    )
}

fn next_value(next: &mut u32) -> Result<ValueId, BuildError> {
    if *next as usize >= MAX_IR_VALUES {
        return Err(BuildError::TooManyValues);
    }
    let value = ValueId(*next);
    *next = next.checked_add(1).ok_or(BuildError::TooManyValues)?;
    Ok(value)
}

fn emit(
    output: &mut Vec<IrInstruction>,
    next: &mut u32,
    types: &mut HashMap<ValueId, ValueType>,
    kind: InstructionKind,
    ty: ValueType,
) -> Result<ValueId, BuildError> {
    if output.len() >= MAX_IR_INSTRUCTIONS {
        return Err(BuildError::TooManyInstructions);
    }
    let result = next_value(next)?;
    output.push(IrInstruction { result, kind });
    types.insert(result, ty);
    Ok(result)
}

fn build_blocks(
    program: &DecodedProgram,
    ranges: &[BlockRange],
    instruction_to_block: &[usize],
    incoming: &[Option<Vec<ValueType>>],
    function_params: &[ValueType],
) -> Result<Function, BuildError> {
    let mut next = 0_u32;
    let mut blocks = Vec::with_capacity(ranges.len());
    let mut total_params = 0_usize;
    let mut total_instructions = 0_usize;
    let mut function_result = None;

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
        let mut value_types = HashMap::new();

        if block_index != 0 {
            for ty in stack_types {
                let value = next_value(&mut next)?;
                params.push(BlockParam { value, ty: *ty });
                stack.push(value);
                value_types.insert(value, *ty);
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

        for (pc, instruction) in program
            .instructions
            .iter()
            .copied()
            .enumerate()
            .take(range.end)
            .skip(range.start)
        {
            match instruction.opcode {
                Opcode::ConstInt => {
                    let value = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::ConstI64(instruction.operand),
                        ValueType::I64,
                    )?;
                    stack.push(value);
                }
                Opcode::LoadLocal => {
                    let index = usize::try_from(instruction.operand)
                        .map_err(|_| BuildError::InvalidOperand { instruction: pc })?;
                    let ty = *function_params
                        .get(index)
                        .ok_or(BuildError::InvalidOperand { instruction: pc })?;
                    let value = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::FunctionParam {
                            index: u32::try_from(index)
                                .map_err(|_| BuildError::InvalidOperand { instruction: pc })?,
                        },
                        ty,
                    )?;
                    stack.push(value);
                }
                Opcode::ConstBool => {
                    let value = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::ConstBool(instruction.operand == 1),
                        ValueType::Bool,
                    )?;
                    stack.push(value);
                }
                Opcode::Add | Opcode::Sub | Opcode::Mul => {
                    let rhs = stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let lhs = stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let kind = match instruction.opcode {
                        Opcode::Add => InstructionKind::AddChecked { lhs, rhs },
                        Opcode::Sub => InstructionKind::SubChecked { lhs, rhs },
                        Opcode::Mul => InstructionKind::MulChecked { lhs, rhs },
                        _ => unreachable!(),
                    };
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        kind,
                        ValueType::I64,
                    )?;
                    stack.push(result);
                }
                Opcode::Neg => {
                    let value = stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::NegChecked { value },
                        ValueType::I64,
                    )?;
                    stack.push(result);
                }
                Opcode::Not => {
                    let value = stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::NotBool { value },
                        ValueType::Bool,
                    )?;
                    stack.push(result);
                }
                Opcode::Equal => {
                    let rhs = stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let lhs = stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let lhs_type = *value_types
                        .get(&lhs)
                        .ok_or(BuildError::TypeMismatch { instruction: pc })?;
                    let rhs_type = *value_types
                        .get(&rhs)
                        .ok_or(BuildError::TypeMismatch { instruction: pc })?;
                    if lhs_type != rhs_type {
                        return Err(BuildError::TypeMismatch { instruction: pc });
                    }
                    let kind = match lhs_type {
                        ValueType::I64 => InstructionKind::EqI64 { lhs, rhs },
                        ValueType::Bool => InstructionKind::EqBool { lhs, rhs },
                        ValueType::Unit => {
                            return Err(BuildError::TypeMismatch { instruction: pc });
                        }
                    };
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        kind,
                        ValueType::Bool,
                    )?;
                    stack.push(result);
                }
                Opcode::Less | Opcode::LessEqual | Opcode::Greater | Opcode::GreaterEqual => {
                    let rhs = stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let lhs = stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let op = match instruction.opcode {
                        Opcode::Less => IntCompare::Lt,
                        Opcode::LessEqual => IntCompare::Le,
                        Opcode::Greater => IntCompare::Gt,
                        Opcode::GreaterEqual => IntCompare::Ge,
                        _ => unreachable!(),
                    };
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::CompareI64 { op, lhs, rhs },
                        ValueType::Bool,
                    )?;
                    stack.push(result);
                }
                Opcode::Pop => {
                    stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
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
                    let condition = stack
                        .pop()
                        .ok_or(BuildError::StackUnderflow { instruction: pc })?;
                    let target = usize::try_from(instruction.operand)
                        .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                    terminator = Some(Terminator::BranchBool {
                        condition,
                        then_target: block_for_instruction(instruction_to_block, pc + 1)?,
                        then_args: stack.clone(),
                        else_target: block_for_instruction(instruction_to_block, target)?,
                        else_args: stack.clone(),
                    });
                }
                Opcode::Halt => {
                    let result_type = match stack.last() {
                        Some(value) => *value_types
                            .get(value)
                            .ok_or(BuildError::TypeMismatch { instruction: pc })?,
                        None => ValueType::Unit,
                    };
                    if function_result.is_some_and(|existing| existing != result_type) {
                        return Err(BuildError::InconsistentReturnType);
                    }
                    function_result = Some(result_type);
                    terminator = Some(Terminator::Return {
                        value: stack.last().copied(),
                    });
                }
                Opcode::Div | Opcode::Mod | Opcode::StoreLocal => {
                    return Err(BuildError::UnsupportedOpcode(instruction.opcode));
                }
            }

            if terminator.is_some() {
                break;
            }
        }

        if terminator.is_none() {
            terminator = Some(Terminator::Jump {
                target: block_for_instruction(instruction_to_block, range.end)?,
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

    let function = Function {
        params: function_params.to_vec(),
        entry: BlockId(0),
        result_type: function_result.unwrap_or(ValueType::Unit),
        blocks,
    };
    function.verify().map_err(BuildError::InvalidIr)?;
    Ok(function)
}

fn pop_value(stack: &mut Vec<ValueId>, instruction: usize) -> Result<ValueId, BuildError> {
    stack
        .pop()
        .ok_or(BuildError::StackUnderflow { instruction })
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct MutableBlockState {
    stack: Vec<ValueType>,
    locals: Vec<Option<ValueType>>,
}

fn mutable_state_param_count(state: &MutableBlockState) -> Result<usize, BuildError> {
    state
        .stack
        .len()
        .checked_add(state.locals.iter().filter(|local| local.is_some()).count())
        .ok_or(BuildError::TooManyBlockParams)
}

struct MutableFlowContext<'a> {
    instruction_to_block: &'a [usize],
    incoming: &'a mut [Option<MutableBlockState>],
    queue: &'a mut VecDeque<usize>,
    param_counts: &'a mut [usize],
    total_params: &'a mut usize,
}

fn merge_mutable_state(
    flow: &mut MutableFlowContext<'_>,
    target: usize,
    candidate: &MutableBlockState,
    instruction: usize,
) -> Result<(), BuildError> {
    let block = BlockId(u32::try_from(target).map_err(|_| BuildError::TooManyBlocks)?);
    if target == 0 && !candidate.stack.is_empty() {
        return Err(BuildError::StackShapeMismatch { block });
    }

    let merged = match &flow.incoming[target] {
        None => candidate.clone(),
        Some(existing) => {
            if existing.stack != candidate.stack || existing.locals.len() != candidate.locals.len()
            {
                return Err(BuildError::StackShapeMismatch { block });
            }
            let mut merged = existing.clone();
            for (current, next) in merged.locals.iter_mut().zip(&candidate.locals) {
                *current = match (*current, *next) {
                    (Some(left), Some(right)) if left == right => Some(left),
                    (Some(_), Some(_)) => {
                        return Err(BuildError::TypeMismatch { instruction });
                    }
                    _ => None,
                };
            }
            merged
        }
    };

    if flow.incoming[target].as_ref() != Some(&merged) {
        let next_count = mutable_state_param_count(&merged)?;
        let previous_count = flow.param_counts[target];
        let updated_total = flow
            .total_params
            .checked_sub(previous_count)
            .and_then(|count| count.checked_add(next_count))
            .ok_or(BuildError::TooManyBlockParams)?;
        if updated_total > MAX_IR_BLOCK_PARAMS {
            return Err(BuildError::TooManyBlockParams);
        }
        *flow.total_params = updated_total;
        flow.param_counts[target] = next_count;
        flow.incoming[target] = Some(merged);
        flow.queue.push_back(target);
    }
    Ok(())
}

fn transfer_mutable_types(
    code: &[Instruction],
    range: BlockRange,
    initial: &MutableBlockState,
    flow: &mut MutableFlowContext<'_>,
) -> Result<(), BuildError> {
    let mut state = initial.clone();
    for (pc, instruction) in code
        .iter()
        .copied()
        .enumerate()
        .take(range.end)
        .skip(range.start)
    {
        match instruction.opcode {
            Opcode::ConstInt => state.stack.push(ValueType::I64),
            Opcode::ConstBool => state.stack.push(ValueType::Bool),
            Opcode::LoadLocal => {
                let index = usize::try_from(instruction.operand)
                    .map_err(|_| BuildError::InvalidOperand { instruction: pc })?;
                let ty = *state
                    .locals
                    .get(index)
                    .ok_or(BuildError::InvalidOperand { instruction: pc })?
                    .as_ref()
                    .ok_or(BuildError::UninitializedLocal {
                        instruction: pc,
                        local: index,
                    })?;
                state.stack.push(ty);
            }
            Opcode::StoreLocal => {
                let index = usize::try_from(instruction.operand)
                    .map_err(|_| BuildError::InvalidOperand { instruction: pc })?;
                let ty = pop_type(&mut state.stack, pc)?;
                let local = state
                    .locals
                    .get_mut(index)
                    .ok_or(BuildError::InvalidOperand { instruction: pc })?;
                *local = Some(ty);
            }
            Opcode::Add | Opcode::Sub | Opcode::Mul => {
                require_type(pop_type(&mut state.stack, pc)?, ValueType::I64, pc)?;
                require_type(pop_type(&mut state.stack, pc)?, ValueType::I64, pc)?;
                state.stack.push(ValueType::I64);
            }
            Opcode::Neg => {
                require_type(pop_type(&mut state.stack, pc)?, ValueType::I64, pc)?;
                state.stack.push(ValueType::I64);
            }
            Opcode::Not => {
                require_type(pop_type(&mut state.stack, pc)?, ValueType::Bool, pc)?;
                state.stack.push(ValueType::Bool);
            }
            Opcode::Equal => {
                let right = pop_type(&mut state.stack, pc)?;
                let left = pop_type(&mut state.stack, pc)?;
                if left != right {
                    return Err(BuildError::TypeMismatch { instruction: pc });
                }
                state.stack.push(ValueType::Bool);
            }
            Opcode::Less | Opcode::LessEqual | Opcode::Greater | Opcode::GreaterEqual => {
                require_type(pop_type(&mut state.stack, pc)?, ValueType::I64, pc)?;
                require_type(pop_type(&mut state.stack, pc)?, ValueType::I64, pc)?;
                state.stack.push(ValueType::Bool);
            }
            Opcode::Pop => {
                pop_type(&mut state.stack, pc)?;
            }
            Opcode::Jump => {
                let target = usize::try_from(instruction.operand)
                    .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                let target_block = flow.instruction_to_block[target];
                merge_mutable_state(flow, target_block, &state, pc)?;
                return Ok(());
            }
            Opcode::JumpIfFalse => {
                require_type(pop_type(&mut state.stack, pc)?, ValueType::Bool, pc)?;
                let target = usize::try_from(instruction.operand)
                    .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                let target_block = flow.instruction_to_block[target];
                merge_mutable_state(flow, target_block, &state, pc)?;
                let fallthrough = pc + 1;
                if fallthrough >= code.len() {
                    return Err(BuildError::InvalidControlFlow { instruction: pc });
                }
                let fallthrough_block = flow.instruction_to_block[fallthrough];
                merge_mutable_state(flow, fallthrough_block, &state, pc)?;
                return Ok(());
            }
            Opcode::Halt => return Ok(()),
            Opcode::Div | Opcode::Mod => {
                return Err(BuildError::UnsupportedOpcode(instruction.opcode));
            }
        }
        if state.stack.len() > MAX_STACK {
            return Err(BuildError::StackLimitExceeded { instruction: pc });
        }
    }

    if range.end >= code.len() {
        return Err(BuildError::InvalidControlFlow {
            instruction: range.end.saturating_sub(1),
        });
    }
    let target_block = flow.instruction_to_block[range.end];
    merge_mutable_state(flow, target_block, &state, range.end.saturating_sub(1))
}

fn mutable_edge_args(
    stack: &[ValueId],
    locals: &[Option<ValueId>],
    target: &MutableBlockState,
    value_types: &HashMap<ValueId, ValueType>,
    instruction: usize,
) -> Result<Vec<ValueId>, BuildError> {
    if stack.len() != target.stack.len() || locals.len() != target.locals.len() {
        return Err(BuildError::StackShapeMismatch { block: BlockId(0) });
    }
    let mut args = stack.to_vec();
    for (index, target_type) in target.locals.iter().enumerate() {
        if let Some(expected) = target_type {
            let value = locals[index].ok_or(BuildError::UninitializedLocal {
                instruction,
                local: index,
            })?;
            if value_types.get(&value) != Some(expected) {
                return Err(BuildError::TypeMismatch { instruction });
            }
            args.push(value);
        }
    }
    Ok(args)
}

fn build_mutable_local_blocks(
    program: &DecodedProgram,
    ranges: &[BlockRange],
    instruction_to_block: &[usize],
    incoming: &[Option<MutableBlockState>],
) -> Result<Function, BuildError> {
    let mut next = 0_u32;
    let mut blocks = Vec::with_capacity(ranges.len());
    let mut total_params = 0_usize;
    let mut total_instructions = 0_usize;
    let mut function_result = None;

    for (block_index, range) in ranges.iter().copied().enumerate() {
        let block_id = BlockId(u32::try_from(block_index).map_err(|_| BuildError::TooManyBlocks)?);
        let state = incoming[block_index]
            .as_ref()
            .ok_or(BuildError::UnreachableBlock(block_id))?;

        let mut params = Vec::with_capacity(mutable_state_param_count(state)?);
        let mut stack = Vec::with_capacity(state.stack.len());
        let mut locals = vec![None; program.local_count];
        let mut value_types = HashMap::new();

        for ty in &state.stack {
            let value = next_value(&mut next)?;
            params.push(BlockParam { value, ty: *ty });
            stack.push(value);
            value_types.insert(value, *ty);
        }
        for (index, ty) in state.locals.iter().enumerate() {
            if let Some(ty) = ty {
                let value = next_value(&mut next)?;
                params.push(BlockParam { value, ty: *ty });
                locals[index] = Some(value);
                value_types.insert(value, *ty);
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
        for (pc, instruction) in program
            .instructions
            .iter()
            .copied()
            .enumerate()
            .take(range.end)
            .skip(range.start)
        {
            match instruction.opcode {
                Opcode::ConstInt => {
                    let value = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::ConstI64(instruction.operand),
                        ValueType::I64,
                    )?;
                    stack.push(value);
                }
                Opcode::ConstBool => {
                    let value = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::ConstBool(instruction.operand == 1),
                        ValueType::Bool,
                    )?;
                    stack.push(value);
                }
                Opcode::LoadLocal => {
                    let index = usize::try_from(instruction.operand)
                        .map_err(|_| BuildError::InvalidOperand { instruction: pc })?;
                    let value = *locals
                        .get(index)
                        .ok_or(BuildError::InvalidOperand { instruction: pc })?
                        .as_ref()
                        .ok_or(BuildError::UninitializedLocal {
                            instruction: pc,
                            local: index,
                        })?;
                    stack.push(value);
                }
                Opcode::StoreLocal => {
                    let index = usize::try_from(instruction.operand)
                        .map_err(|_| BuildError::InvalidOperand { instruction: pc })?;
                    let value = pop_value(&mut stack, pc)?;
                    let local = locals
                        .get_mut(index)
                        .ok_or(BuildError::InvalidOperand { instruction: pc })?;
                    *local = Some(value);
                }
                Opcode::Add | Opcode::Sub | Opcode::Mul => {
                    let rhs = pop_value(&mut stack, pc)?;
                    let lhs = pop_value(&mut stack, pc)?;
                    let kind = match instruction.opcode {
                        Opcode::Add => InstructionKind::AddChecked { lhs, rhs },
                        Opcode::Sub => InstructionKind::SubChecked { lhs, rhs },
                        Opcode::Mul => InstructionKind::MulChecked { lhs, rhs },
                        _ => unreachable!(),
                    };
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        kind,
                        ValueType::I64,
                    )?;
                    stack.push(result);
                }
                Opcode::Neg => {
                    let value = pop_value(&mut stack, pc)?;
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::NegChecked { value },
                        ValueType::I64,
                    )?;
                    stack.push(result);
                }
                Opcode::Not => {
                    let value = pop_value(&mut stack, pc)?;
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::NotBool { value },
                        ValueType::Bool,
                    )?;
                    stack.push(result);
                }
                Opcode::Equal => {
                    let rhs = pop_value(&mut stack, pc)?;
                    let lhs = pop_value(&mut stack, pc)?;
                    let lhs_type = *value_types
                        .get(&lhs)
                        .ok_or(BuildError::TypeMismatch { instruction: pc })?;
                    let rhs_type = *value_types
                        .get(&rhs)
                        .ok_or(BuildError::TypeMismatch { instruction: pc })?;
                    if lhs_type != rhs_type {
                        return Err(BuildError::TypeMismatch { instruction: pc });
                    }
                    let kind = match lhs_type {
                        ValueType::I64 => InstructionKind::EqI64 { lhs, rhs },
                        ValueType::Bool => InstructionKind::EqBool { lhs, rhs },
                        ValueType::Unit => {
                            return Err(BuildError::TypeMismatch { instruction: pc });
                        }
                    };
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        kind,
                        ValueType::Bool,
                    )?;
                    stack.push(result);
                }
                Opcode::Less | Opcode::LessEqual | Opcode::Greater | Opcode::GreaterEqual => {
                    let rhs = pop_value(&mut stack, pc)?;
                    let lhs = pop_value(&mut stack, pc)?;
                    let op = match instruction.opcode {
                        Opcode::Less => IntCompare::Lt,
                        Opcode::LessEqual => IntCompare::Le,
                        Opcode::Greater => IntCompare::Gt,
                        Opcode::GreaterEqual => IntCompare::Ge,
                        _ => unreachable!(),
                    };
                    let result = emit(
                        &mut output,
                        &mut next,
                        &mut value_types,
                        InstructionKind::CompareI64 { op, lhs, rhs },
                        ValueType::Bool,
                    )?;
                    stack.push(result);
                }
                Opcode::Pop => {
                    pop_value(&mut stack, pc)?;
                }
                Opcode::Jump => {
                    let target = usize::try_from(instruction.operand)
                        .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                    let target_block = instruction_to_block[target];
                    let target_state = incoming[target_block]
                        .as_ref()
                        .ok_or(BuildError::UnreachableBlock(BlockId(target_block as u32)))?;
                    let args = mutable_edge_args(&stack, &locals, target_state, &value_types, pc)?;
                    terminator = Some(Terminator::Jump {
                        target: block_for_instruction(instruction_to_block, target)?,
                        args,
                    });
                }
                Opcode::JumpIfFalse => {
                    let condition = pop_value(&mut stack, pc)?;
                    let target = usize::try_from(instruction.operand)
                        .map_err(|_| BuildError::InvalidControlFlow { instruction: pc })?;
                    let then_pc = pc + 1;
                    let then_block = instruction_to_block[then_pc];
                    let else_block = instruction_to_block[target];
                    let then_state = incoming[then_block]
                        .as_ref()
                        .ok_or(BuildError::UnreachableBlock(BlockId(then_block as u32)))?;
                    let else_state = incoming[else_block]
                        .as_ref()
                        .ok_or(BuildError::UnreachableBlock(BlockId(else_block as u32)))?;
                    let then_args =
                        mutable_edge_args(&stack, &locals, then_state, &value_types, pc)?;
                    let else_args =
                        mutable_edge_args(&stack, &locals, else_state, &value_types, pc)?;
                    terminator = Some(Terminator::BranchBool {
                        condition,
                        then_target: block_for_instruction(instruction_to_block, then_pc)?,
                        then_args,
                        else_target: block_for_instruction(instruction_to_block, target)?,
                        else_args,
                    });
                }
                Opcode::Halt => {
                    let result_type = match stack.last() {
                        Some(value) => *value_types
                            .get(value)
                            .ok_or(BuildError::TypeMismatch { instruction: pc })?,
                        None => ValueType::Unit,
                    };
                    if function_result.is_some_and(|existing| existing != result_type) {
                        return Err(BuildError::InconsistentReturnType);
                    }
                    function_result = Some(result_type);
                    terminator = Some(Terminator::Return {
                        value: stack.last().copied(),
                    });
                }
                Opcode::Div | Opcode::Mod => {
                    return Err(BuildError::UnsupportedOpcode(instruction.opcode));
                }
            }

            if output.len() > MAX_IR_INSTRUCTIONS {
                return Err(BuildError::TooManyInstructions);
            }
            if terminator.is_some() {
                break;
            }
        }

        if terminator.is_none() {
            let target_block = instruction_to_block[range.end];
            let target_state = incoming[target_block]
                .as_ref()
                .ok_or(BuildError::UnreachableBlock(BlockId(target_block as u32)))?;
            let args =
                mutable_edge_args(&stack, &locals, target_state, &value_types, range.end - 1)?;
            terminator = Some(Terminator::Jump {
                target: block_for_instruction(instruction_to_block, range.end)?,
                args,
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

    let function = Function {
        params: Vec::new(),
        entry: BlockId(0),
        result_type: function_result.unwrap_or(ValueType::Unit),
        blocks,
    };
    function.verify().map_err(BuildError::InvalidIr)?;
    Ok(function)
}

fn build_ir_with_mutable_locals(program: &DecodedProgram) -> Result<Function, BuildError> {
    if program.local_count > MAX_LOCALS {
        return Err(BuildError::TooManyLocals);
    }
    if program.instructions.is_empty()
        || program.instructions.len() > MAX_INSTRUCTIONS
        || program.instructions.last().map(|item| item.opcode) != Some(Opcode::Halt)
    {
        return Err(BuildError::InvalidControlFlow { instruction: 0 });
    }
    if program.instructions[..program.instructions.len() - 1]
        .iter()
        .any(|item| item.opcode == Opcode::Halt)
    {
        return Err(BuildError::InvalidControlFlow { instruction: 0 });
    }

    let count = program.instructions.len();
    let mut leaders = vec![false; count];
    leaders[0] = true;
    for (pc, instruction) in program.instructions.iter().enumerate() {
        let requires_zero_operand = matches!(
            instruction.opcode,
            Opcode::Add
                | Opcode::Sub
                | Opcode::Mul
                | Opcode::Div
                | Opcode::Mod
                | Opcode::Neg
                | Opcode::Not
                | Opcode::Equal
                | Opcode::Less
                | Opcode::LessEqual
                | Opcode::Greater
                | Opcode::GreaterEqual
                | Opcode::Pop
                | Opcode::Halt
        );
        if requires_zero_operand && instruction.operand != 0 {
            return Err(BuildError::InvalidOperand { instruction: pc });
        }
        if instruction.opcode == Opcode::ConstBool
            && instruction.operand != 0
            && instruction.operand != 1
        {
            return Err(BuildError::InvalidOperand { instruction: pc });
        }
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
            Opcode::Div | Opcode::Mod => {
                return Err(BuildError::UnsupportedOpcode(instruction.opcode));
            }
            _ => {}
        }
    }

    let starts: Vec<usize> = leaders
        .iter()
        .enumerate()
        .filter_map(|(index, is_leader)| is_leader.then_some(index))
        .collect();
    if starts.len() > MAX_IR_BLOCKS {
        return Err(BuildError::TooManyBlocks);
    }
    let local_state_slots = program
        .local_count
        .checked_mul(starts.len())
        .ok_or(BuildError::TooManyLocalStateSlots)?;
    if local_state_slots > MAX_IR_VALUES {
        return Err(BuildError::TooManyLocalStateSlots);
    }

    let mut ranges = Vec::with_capacity(starts.len());
    let mut instruction_to_block = vec![0_usize; count];
    for (index, start) in starts.iter().copied().enumerate() {
        let end = starts.get(index + 1).copied().unwrap_or(count);
        ranges.push(BlockRange { start, end });
        instruction_to_block[start..end].fill(index);
    }

    let mut incoming = vec![None; ranges.len()];
    incoming[0] = Some(MutableBlockState {
        stack: Vec::new(),
        locals: vec![None; program.local_count],
    });
    let mut queue = VecDeque::from([0_usize]);
    let mut param_counts = vec![0_usize; ranges.len()];
    let mut total_params = 0_usize;

    while let Some(block_index) = queue.pop_front() {
        let initial = incoming[block_index]
            .as_ref()
            .expect("queued blocks have an incoming state")
            .clone();
        let mut flow = MutableFlowContext {
            instruction_to_block: &instruction_to_block,
            incoming: &mut incoming,
            queue: &mut queue,
            param_counts: &mut param_counts,
            total_params: &mut total_params,
        };
        transfer_mutable_types(
            &program.instructions,
            ranges[block_index],
            &initial,
            &mut flow,
        )?;
    }

    for (index, state) in incoming.iter().enumerate() {
        if state.is_none() {
            return Err(BuildError::UnreachableBlock(BlockId(
                u32::try_from(index).map_err(|_| BuildError::TooManyBlocks)?,
            )));
        }
    }

    build_mutable_local_blocks(program, &ranges, &instruction_to_block, &incoming)
}

/// Build verified IR from a decoded THXB v1 program.
pub fn build_ir(program: &DecodedProgram) -> Result<Function, BuildError> {
    if program.local_count == 0 {
        build_ir_with_params(program, &[])
    } else {
        build_ir_with_mutable_locals(program)
    }
}

/// Build verified IR from THXB v1 bytecode whose local slots are read-only
/// function arguments. StoreLocal remains unsupported in this lowering path.
pub fn build_ir_with_params(
    program: &DecodedProgram,
    function_params: &[ValueType],
) -> Result<Function, BuildError> {
    if program.local_count != function_params.len() {
        return Err(BuildError::FunctionParameterCountMismatch {
            expected: program.local_count,
            actual: function_params.len(),
        });
    }
    if let Some(index) = function_params.iter().position(|ty| *ty == ValueType::Unit) {
        return Err(BuildError::UnsupportedFunctionParameterType { index });
    }
    if function_params.len() > crate::ir::MAX_IR_FUNCTION_PARAMS {
        return Err(BuildError::TooManyFunctionParams);
    }
    if program.instructions.is_empty()
        || program.instructions.len() > MAX_INSTRUCTIONS
        || program.instructions.last().map(|item| item.opcode) != Some(Opcode::Halt)
    {
        return Err(BuildError::InvalidControlFlow { instruction: 0 });
    }
    if program.instructions[..program.instructions.len() - 1]
        .iter()
        .any(|item| item.opcode == Opcode::Halt)
    {
        return Err(BuildError::InvalidControlFlow { instruction: 0 });
    }

    let count = program.instructions.len();
    let mut leaders = vec![false; count];
    leaders[0] = true;
    for (pc, instruction) in program.instructions.iter().enumerate() {
        let requires_zero_operand = matches!(
            instruction.opcode,
            Opcode::Add
                | Opcode::Sub
                | Opcode::Mul
                | Opcode::Div
                | Opcode::Mod
                | Opcode::Neg
                | Opcode::Not
                | Opcode::Equal
                | Opcode::Less
                | Opcode::LessEqual
                | Opcode::Greater
                | Opcode::GreaterEqual
                | Opcode::Pop
                | Opcode::Halt
        );
        if requires_zero_operand && instruction.operand != 0 {
            return Err(BuildError::InvalidOperand { instruction: pc });
        }
        if instruction.opcode == Opcode::ConstBool
            && instruction.operand != 0
            && instruction.operand != 1
        {
            return Err(BuildError::InvalidOperand { instruction: pc });
        }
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
            Opcode::StoreLocal | Opcode::Div | Opcode::Mod => {
                return Err(BuildError::UnsupportedOpcode(instruction.opcode));
            }
            _ => {}
        }
    }

    let starts: Vec<usize> = leaders
        .iter()
        .enumerate()
        .filter_map(|(index, is_leader)| is_leader.then_some(index))
        .collect();
    if starts.len() > MAX_IR_BLOCKS {
        return Err(BuildError::TooManyBlocks);
    }

    let mut ranges = Vec::with_capacity(starts.len());
    let mut instruction_to_block = vec![0_usize; count];
    for (index, start) in starts.iter().copied().enumerate() {
        let end = starts.get(index + 1).copied().unwrap_or(count);
        ranges.push(BlockRange { start, end });
        instruction_to_block[start..end].fill(index);
    }

    let mut incoming = vec![None; ranges.len()];
    incoming[0] = Some(Vec::new());
    let mut queue = VecDeque::from([0_usize]);
    let mut total_params = 0_usize;
    let transfer_context = TransferContext {
        function_params,
        instruction_to_block: &instruction_to_block,
    };

    while let Some(block_index) = queue.pop_front() {
        let initial = incoming[block_index]
            .as_ref()
            .expect("queued blocks have an incoming stack")
            .clone();
        transfer_types(
            &program.instructions,
            ranges[block_index],
            &initial,
            &transfer_context,
            &mut incoming,
            &mut queue,
            &mut total_params,
        )?;
    }

    for (index, state) in incoming.iter().enumerate() {
        if state.is_none() {
            return Err(BuildError::UnreachableBlock(BlockId(
                u32::try_from(index).map_err(|_| BuildError::TooManyBlocks)?,
            )));
        }
    }

    build_blocks(
        program,
        &ranges,
        &instruction_to_block,
        &incoming,
        function_params,
    )
}

/// Decode THXB bytes and build verified IR in one operation.
pub fn decode_and_build_ir(bytes: &[u8]) -> Result<Function, BuildError> {
    let program = decode_program(bytes).map_err(BuildError::Decode)?;
    build_ir(&program)
}

#[cfg(test)]
mod tests {
    use super::*;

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
    fn decodes_thxb_bytes_and_builds_verified_ir() {
        let code = [
            (Opcode::ConstInt, 19_i64),
            (Opcode::ConstInt, 23_i64),
            (Opcode::Add, 0_i64),
            (Opcode::Halt, 0_i64),
        ];
        let mut bytes = Vec::from(*crate::bytecode::MAGIC);
        bytes.extend_from_slice(&crate::bytecode::FORMAT_MAJOR.to_le_bytes());
        bytes.extend_from_slice(&crate::bytecode::FORMAT_MINOR.to_le_bytes());
        bytes.extend_from_slice(&(code.len() as u32).to_le_bytes());
        bytes.extend_from_slice(&0_u32.to_le_bytes());
        for (opcode, operand) in code {
            bytes.push(opcode as u8);
            bytes.extend_from_slice(&operand.to_le_bytes());
        }

        let function = decode_and_build_ir(&bytes).unwrap();
        assert_eq!(function.result_type, ValueType::I64);
        assert_eq!(function.verify(), Ok(()));
    }

    #[test]
    fn rejects_invalid_boolean_and_simple_opcode_operands() {
        assert_eq!(
            build_ir(&program(&[(Opcode::ConstBool, 2), (Opcode::Halt, 0),])),
            Err(BuildError::InvalidOperand { instruction: 0 })
        );
        assert_eq!(
            build_ir(&program(&[(Opcode::Halt, 1)])),
            Err(BuildError::InvalidOperand { instruction: 0 })
        );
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
    fn builds_integer_and_boolean_equality() {
        let integer = build_ir(&program(&[
            (Opcode::ConstInt, 4),
            (Opcode::ConstInt, 4),
            (Opcode::Equal, 0),
            (Opcode::Halt, 0),
        ]))
        .unwrap();
        assert_eq!(integer.result_type, ValueType::Bool);
        assert!(matches!(
            integer.blocks[0].instructions[2].kind,
            InstructionKind::EqI64 { .. }
        ));

        let boolean = build_ir(&program(&[
            (Opcode::ConstBool, 1),
            (Opcode::ConstBool, 0),
            (Opcode::Equal, 0),
            (Opcode::Halt, 0),
        ]))
        .unwrap();
        assert!(matches!(
            boolean.blocks[0].instructions[2].kind,
            InstructionKind::EqBool { .. }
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
        assert_eq!(function.blocks[3].params.len(), 1);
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
        assert!(matches!(error, Err(BuildError::StackShapeMismatch { .. })));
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
    fn builds_typed_i64_and_bool_function_parameters() {
        let mut integer_program = program(&[
            (Opcode::LoadLocal, 0),
            (Opcode::LoadLocal, 1),
            (Opcode::Add, 0),
            (Opcode::Halt, 0),
        ]);
        integer_program.local_count = 2;
        let integer =
            build_ir_with_params(&integer_program, &[ValueType::I64, ValueType::I64]).unwrap();
        assert_eq!(integer.params, vec![ValueType::I64, ValueType::I64]);
        assert!(matches!(
            integer.blocks[0].instructions[0].kind,
            InstructionKind::FunctionParam { index: 0 }
        ));
        assert!(matches!(
            integer.blocks[0].instructions[1].kind,
            InstructionKind::FunctionParam { index: 1 }
        ));
        assert_eq!(integer.verify(), Ok(()));

        let mut boolean_program =
            program(&[(Opcode::LoadLocal, 0), (Opcode::Not, 0), (Opcode::Halt, 0)]);
        boolean_program.local_count = 1;
        let boolean = build_ir_with_params(&boolean_program, &[ValueType::Bool]).unwrap();
        assert_eq!(boolean.result_type, ValueType::Bool);
        assert_eq!(boolean.verify(), Ok(()));
    }

    #[test]
    fn rejects_function_parameter_signature_mismatches() {
        let mut input = program(&[(Opcode::LoadLocal, 0), (Opcode::Halt, 0)]);
        input.local_count = 1;
        assert_eq!(
            build_ir_with_params(&input, &[]),
            Err(BuildError::FunctionParameterCountMismatch {
                expected: 1,
                actual: 0,
            })
        );
        assert_eq!(
            build_ir_with_params(&input, &[ValueType::Unit]),
            Err(BuildError::UnsupportedFunctionParameterType { index: 0 })
        );

        let mut bool_operation =
            program(&[(Opcode::LoadLocal, 0), (Opcode::Not, 0), (Opcode::Halt, 0)]);
        bool_operation.local_count = 1;
        assert!(matches!(
            build_ir_with_params(&bool_operation, &[ValueType::I64]),
            Err(BuildError::TypeMismatch { instruction: 1 })
        ));
    }

    #[test]
    fn builds_mutable_local_variables_into_ssa_values() {
        let mut input = program(&[
            (Opcode::ConstInt, 40),
            (Opcode::StoreLocal, 0),
            (Opcode::LoadLocal, 0),
            (Opcode::ConstInt, 2),
            (Opcode::Add, 0),
            (Opcode::StoreLocal, 0),
            (Opcode::LoadLocal, 0),
            (Opcode::ConstInt, 1),
            (Opcode::Mul, 0),
            (Opcode::Halt, 0),
        ]);
        input.local_count = 1;
        let function = build_ir(&input).unwrap();
        assert_eq!(function.params, Vec::<ValueType>::new());
        assert_eq!(function.result_type, ValueType::I64);
        assert_eq!(function.verify(), Ok(()));
        assert_eq!(function.blocks[0].instructions.len(), 5);
        assert!(matches!(
            function.blocks[0].instructions[2].kind,
            InstructionKind::AddChecked { .. }
        ));
    }

    #[test]
    fn rejects_uninitialized_locals_and_local_control_flow() {
        let mut uninitialized = program(&[(Opcode::LoadLocal, 0), (Opcode::Halt, 0)]);
        uninitialized.local_count = 1;
        assert_eq!(
            build_ir(&uninitialized),
            Err(BuildError::UninitializedLocal {
                instruction: 0,
                local: 0,
            })
        );

        let mut branched = program(&[
            (Opcode::ConstBool, 0),
            (Opcode::JumpIfFalse, 4),
            (Opcode::ConstInt, 1),
            (Opcode::StoreLocal, 0),
            (Opcode::Halt, 0),
        ]);
        branched.local_count = 1;
        assert!(build_ir(&branched).is_ok());
    }

    #[test]
    fn lowers_mutable_locals_across_branch_merges() {
        let mut input = program(&[
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 5),
            (Opcode::ConstInt, 10),
            (Opcode::StoreLocal, 0),
            (Opcode::Jump, 7),
            (Opcode::ConstInt, 20),
            (Opcode::StoreLocal, 0),
            (Opcode::LoadLocal, 0),
            (Opcode::Halt, 0),
        ]);
        input.local_count = 1;

        let function = build_ir(&input).unwrap();
        assert_eq!(function.result_type, ValueType::I64);
        assert_eq!(function.verify(), Ok(()));
        assert_eq!(function.blocks[3].params.len(), 1);
        assert!(matches!(
            function.blocks[0].terminator,
            Some(Terminator::BranchBool { .. })
        ));
    }

    #[test]
    fn lowers_loop_carried_mutable_locals_through_block_parameters() {
        let mut input = program(&[
            (Opcode::ConstInt, 1),
            (Opcode::StoreLocal, 0),
            (Opcode::ConstBool, 0),
            (Opcode::JumpIfFalse, 7),
            (Opcode::ConstInt, 2),
            (Opcode::StoreLocal, 0),
            (Opcode::Jump, 2),
            (Opcode::LoadLocal, 0),
            (Opcode::Halt, 0),
        ]);
        input.local_count = 1;

        let function = build_ir(&input).unwrap();
        assert_eq!(function.result_type, ValueType::I64);
        assert_eq!(function.verify(), Ok(()));
        assert_eq!(function.blocks[1].params.len(), 1);
        assert_eq!(function.blocks[3].params.len(), 1);
    }

    #[test]
    fn rejects_local_read_when_only_one_branch_initializes_it() {
        let mut input = program(&[
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 4),
            (Opcode::ConstInt, 7),
            (Opcode::StoreLocal, 0),
            (Opcode::LoadLocal, 0),
            (Opcode::Halt, 0),
        ]);
        input.local_count = 1;

        assert!(matches!(
            build_ir(&input),
            Err(BuildError::UninitializedLocal { local: 0, .. })
        ));
    }

    #[test]
    fn bounds_mutable_local_dataflow_state_across_many_blocks() {
        let mut input = program(&[
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 4),
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 6),
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 8),
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 10),
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 12),
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 14),
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 16),
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 18),
            (Opcode::ConstBool, 1),
            (Opcode::JumpIfFalse, 19),
            (Opcode::Jump, 19),
            (Opcode::Halt, 0),
        ]);
        input.local_count = MAX_LOCALS;

        assert_eq!(build_ir(&input), Err(BuildError::TooManyLocalStateSlots));
    }

    #[test]
    fn rejects_unreachable_bytecode_blocks() {
        assert!(matches!(
            build_ir(&program(&[
                (Opcode::Jump, 2),
                (Opcode::ConstInt, 1),
                (Opcode::Halt, 0),
            ])),
            Err(BuildError::UnreachableBlock(_))
        ));
    }
}
