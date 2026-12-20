use std::collections::HashMap;

use cranelift_codegen::ir::{
    types, AbiParam, Function, InstBuilder, MemFlagsData, Signature, UserFuncName,
};
use cranelift_codegen::Context;
use cranelift_codegen::ir::condcodes::IntCC;
use cranelift_codegen::ir::instructions::BlockArg;
use cranelift_frontend::{FunctionBuilder, FunctionBuilderContext};
use cranelift_module::{Linkage, Module};
use cranelift_object::ObjectModule;

use crate::ir::{
    Function as ThangixFunction, InstructionKind, IntCompare, Terminator, ValueId, ValueType,
};

const EXEC_STATUS_OK: i64 = 0;
const EXEC_STATUS_ARITHMETIC_OVERFLOW: i64 = 13;

#[derive(Debug, PartialEq, Eq)]
pub enum LowerError {
    InvalidIr(String),
    UnsupportedControlFlow,
    UnsupportedResultType,
    UnsupportedBlockParameters,
}

impl std::fmt::Display for LowerError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for LowerError {}

type ClifValue = cranelift_codegen::ir::Value;

fn lookup(values: &HashMap<ValueId, ClifValue>, id: ValueId) -> Result<ClifValue, LowerError> {
    values
        .get(&id)
        .copied()
        .ok_or_else(|| LowerError::InvalidIr(format!("missing lowered value {}", id.0)))
}

fn bool_i8(builder: &mut FunctionBuilder<'_>, condition: ClifValue) -> ClifValue {
    let yes = builder.ins().iconst(types::I8, 1);
    let no = builder.ins().iconst(types::I8, 0);
    builder.ins().select(condition, yes, no)
}

fn compare_condition(op: IntCompare) -> IntCC {
    match op {
        IntCompare::Lt => IntCC::SignedLessThan,
        IntCompare::Le => IntCC::SignedLessThanOrEqual,
        IntCompare::Gt => IntCC::SignedGreaterThan,
        IntCompare::Ge => IntCC::SignedGreaterThanOrEqual,
    }
}

fn clif_type(ty: ValueType) -> Result<cranelift_codegen::ir::Type, LowerError> {
    match ty {
        ValueType::I64 => Ok(types::I64),
        ValueType::Bool => Ok(types::I8),
        ValueType::Unit => Err(LowerError::UnsupportedResultType),
    }
}

/// Lower the verified, single-block scalar IR subset to an isolated C-ABI
/// function: i32 fn(i64 *output). Status 13 preserves the VM overflow status.
pub fn define_function(
    module: &mut ObjectModule,
    source: &ThangixFunction,
    symbol: &str,
) -> Result<(), LowerError> {
    source
        .verify()
        .map_err(|error| LowerError::InvalidIr(error.to_string()))?;

    if source.blocks.len() != 1 {
        return Err(LowerError::UnsupportedControlFlow);
    }
    let block = &source.blocks[0];
    if !block.params.is_empty() {
        return Err(LowerError::UnsupportedBlockParameters);
    }
    let return_value = match block.terminator.as_ref() {
        Some(Terminator::Return { value }) => *value,
        _ => return Err(LowerError::UnsupportedControlFlow),
    };
    match (source.result_type, return_value) {
        (ValueType::Unit, None) | (ValueType::I64 | ValueType::Bool, Some(_)) => {}
        _ => return Err(LowerError::UnsupportedResultType),
    }

    let signature = Signature {
        params: vec![AbiParam::new(types::I64)],
        returns: vec![AbiParam::new(types::I32)],
        ..Signature::new(module.target_config().default_call_conv)
    };
    let function_id = module
        .declare_function(symbol, Linkage::Export, &signature)
        .map_err(|error| LowerError::InvalidIr(error.to_string()))?;

    let mut context = Context::new();
    context.func = Function::with_name_signature(
        UserFuncName::user(0, function_id.as_u32()),
        signature,
    );

    let mut builder_context = FunctionBuilderContext::new();
    {
        let mut builder = FunctionBuilder::new(&mut context.func, &mut builder_context);
        let entry = builder.create_block();
        let overflow_block = builder.create_block();

        builder.switch_to_block(entry);
        builder.append_block_params_for_function_params(entry);
        builder.ensure_inserted_block();
        let mut output_ptr = builder.block_params(entry)[0];
        let mut values: HashMap<ValueId, ClifValue> = HashMap::new();
        let mut value_types: HashMap<ValueId, ValueType> = HashMap::new();
        let mut ordered_values: Vec<ValueId> = Vec::new();

        for instruction in &block.instructions {
            let checked = match &instruction.kind {
                InstructionKind::AddChecked { lhs, rhs } => {
                    Some(builder.ins().sadd_overflow(
                        lookup(&values, *lhs)?,
                        lookup(&values, *rhs)?,
                    ))
                }
                InstructionKind::SubChecked { lhs, rhs } => {
                    Some(builder.ins().ssub_overflow(
                        lookup(&values, *lhs)?,
                        lookup(&values, *rhs)?,
                    ))
                }
                InstructionKind::MulChecked { lhs, rhs } => {
                    Some(builder.ins().smul_overflow(
                        lookup(&values, *lhs)?,
                        lookup(&values, *rhs)?,
                    ))
                }
                InstructionKind::NegChecked { value } => {
                    let zero = builder.ins().iconst(types::I64, 0);
                    Some(builder.ins().ssub_overflow(zero, lookup(&values, *value)?))
                }
                _ => None,
            };

            if let Some((result, overflow)) = checked {
                values.insert(instruction.result, result);
                value_types.insert(instruction.result, ValueType::I64);
                ordered_values.push(instruction.result);

                let continuation = builder.create_block();
                let continuation_ptr = builder.append_block_param(continuation, types::I64);
                let mut continuation_values = HashMap::new();
                let mut branch_args = Vec::with_capacity(ordered_values.len() + 1);
                branch_args.push(BlockArg::Value(output_ptr));

                for id in &ordered_values {
                    let ty = clif_type(value_types[id])?;
                    let param = builder.append_block_param(continuation, ty);
                    continuation_values.insert(*id, param);
                    branch_args.push(BlockArg::Value(lookup(&values, *id)?));
                }

                builder.ins().brif(
                    overflow,
                    overflow_block,
                    &[],
                    continuation,
                    &branch_args,
                );
                builder.switch_to_block(continuation);
                output_ptr = continuation_ptr;
                values = continuation_values;
                continue;
            }

            let (result, result_type) = match &instruction.kind {
                InstructionKind::ConstI64(value) => (
                    builder.ins().iconst(types::I64, *value),
                    ValueType::I64,
                ),
                InstructionKind::ConstBool(value) => (
                    builder.ins().iconst(types::I8, if *value { 1 } else { 0 }),
                    ValueType::Bool,
                ),
                InstructionKind::EqI64 { lhs, rhs } => {
                    let condition = builder.ins().icmp(
                        IntCC::Equal,
                        lookup(&values, *lhs)?,
                        lookup(&values, *rhs)?,
                    );
                    (bool_i8(&mut builder, condition), ValueType::Bool)
                }
                InstructionKind::EqBool { lhs, rhs } => {
                    let condition = builder.ins().icmp(
                        IntCC::Equal,
                        lookup(&values, *lhs)?,
                        lookup(&values, *rhs)?,
                    );
                    (bool_i8(&mut builder, condition), ValueType::Bool)
                }
                InstructionKind::CompareI64 { op, lhs, rhs } => {
                    let condition = builder.ins().icmp(
                        compare_condition(*op),
                        lookup(&values, *lhs)?,
                        lookup(&values, *rhs)?,
                    );
                    (bool_i8(&mut builder, condition), ValueType::Bool)
                }
                InstructionKind::NotBool { value } => {
                    let condition =
                        builder
                            .ins()
                            .icmp_imm_s(IntCC::Equal, lookup(&values, *value)?, 0);
                    (bool_i8(&mut builder, condition), ValueType::Bool)
                }
                InstructionKind::AddChecked { .. }
                | InstructionKind::SubChecked { .. }
                | InstructionKind::MulChecked { .. }
                | InstructionKind::NegChecked { .. } => unreachable!(),
            };

            values.insert(instruction.result, result);
            value_types.insert(instruction.result, result_type);
            ordered_values.push(instruction.result);
        }

        if let Some(result_id) = return_value {
            let result = lookup(&values, result_id)?;
            match source.result_type {
                ValueType::I64 => {
                    builder.ins().store(MemFlagsData::new(), result, output_ptr, 0);
                }
                ValueType::Bool => {
                    // The private ABI exposes an i64 output slot; widen the
                    // canonical i8 boolean before storing the full slot.
                    let widened = builder.ins().uextend(types::I64, result);
                    builder
                        .ins()
                        .store(MemFlagsData::new(), widened, output_ptr, 0);
                }
                ValueType::Unit => return Err(LowerError::UnsupportedResultType),
            }
        }

        let success_status = builder.ins().iconst(types::I32, EXEC_STATUS_OK);
        builder.ins().return_(&[success_status]);

        // Fill the overflow block only after the entry/continuation chain has
        // been terminated. Cranelift forbids switching away from a pristine block.
        builder.switch_to_block(overflow_block);
        let overflow_status =
            builder
                .ins()
                .iconst(types::I32, EXEC_STATUS_ARITHMETIC_OVERFLOW);
        builder.ins().return_(&[overflow_status]);

        builder.seal_all_blocks();
        builder.finalize(module.target_config());
    }

    module
        .define_function(function_id, &mut context)
        .map_err(|error| LowerError::InvalidIr(format!("{error:?}")))?;
    Ok(())
}
