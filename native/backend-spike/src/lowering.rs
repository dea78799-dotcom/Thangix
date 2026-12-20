use std::collections::HashMap;

use cranelift_codegen::ir::{
    types, AbiParam, Function, InstBuilder, MemFlagsData, Signature, UserFuncName,
};
use cranelift_codegen::ir::condcodes::IntCC;
use cranelift_codegen::ir::instructions::BlockArg;
use cranelift_codegen::Context;
use cranelift_frontend::{FunctionBuilder, FunctionBuilderContext};
use cranelift_module::{Linkage, Module};
use cranelift_object::ObjectModule;

use crate::ir::{
    BasicBlock, BlockId, Function as ThangixFunction, InstructionKind, IntCompare, Terminator,
    ValueId, ValueType,
};

const EXEC_STATUS_OK: i64 = 0;
const EXEC_STATUS_ARITHMETIC_OVERFLOW: i64 = 13;
const EXEC_STATUS_INVALID_ARGUMENT: i64 = 14;

#[derive(Debug, PartialEq, Eq)]
pub enum LowerError {
    InvalidIr(String),
    UnsupportedResultType,
}

impl std::fmt::Display for LowerError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for LowerError {}

type ClifValue = cranelift_codegen::ir::Value;
type ClifBlock = cranelift_codegen::ir::Block;

fn lookup(values: &HashMap<ValueId, ClifValue>, id: ValueId) -> Result<ClifValue, LowerError> {
    values
        .get(&id)
        .copied()
        .ok_or_else(|| LowerError::InvalidIr(format!("missing lowered value {}", id.0)))
}

fn lookup_block(
    blocks: &HashMap<BlockId, ClifBlock>,
    id: BlockId,
) -> Result<ClifBlock, LowerError> {
    blocks
        .get(&id)
        .copied()
        .ok_or_else(|| LowerError::InvalidIr(format!("missing lowered block {}", id.0)))
}

fn edge_arguments(
    output_ptr: ClifValue,
    ids: &[ValueId],
    values: &HashMap<ValueId, ClifValue>,
) -> Result<Vec<BlockArg>, LowerError> {
    let mut args = Vec::with_capacity(ids.len() + 1);
    args.push(BlockArg::Value(output_ptr));
    for id in ids {
        args.push(BlockArg::Value(lookup(values, *id)?));
    }
    Ok(args)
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

fn lower_instruction(
    builder: &mut FunctionBuilder<'_>,
    kind: &InstructionKind,
    values: &HashMap<ValueId, ClifValue>,
) -> Result<(ClifValue, ValueType), LowerError> {
    let result = match kind {
        InstructionKind::ConstI64(value) => {
            (builder.ins().iconst(types::I64, *value), ValueType::I64)
        }
        InstructionKind::ConstBool(value) => (
            builder.ins().iconst(types::I8, if *value { 1 } else { 0 }),
            ValueType::Bool,
        ),
        InstructionKind::EqI64 { lhs, rhs } | InstructionKind::EqBool { lhs, rhs } => {
            let condition = builder.ins().icmp(
                IntCC::Equal,
                lookup(values, *lhs)?,
                lookup(values, *rhs)?,
            );
            (bool_i8(builder, condition), ValueType::Bool)
        }
        InstructionKind::CompareI64 { op, lhs, rhs } => {
            let condition = builder.ins().icmp(
                compare_condition(*op),
                lookup(values, *lhs)?,
                lookup(values, *rhs)?,
            );
            (bool_i8(builder, condition), ValueType::Bool)
        }
        InstructionKind::NotBool { value } => {
            let condition =
                builder
                    .ins()
                    .icmp_imm_s(IntCC::Equal, lookup(values, *value)?, 0);
            (bool_i8(builder, condition), ValueType::Bool)
        }
        InstructionKind::AddChecked { .. }
        | InstructionKind::SubChecked { .. }
        | InstructionKind::MulChecked { .. }
        | InstructionKind::NegChecked { .. } => {
            return Err(LowerError::InvalidIr(
                "checked instruction reached non-checked lowering path".to_owned(),
            ));
        }
    };
    Ok(result)
}

fn lower_checked_instruction(
    builder: &mut FunctionBuilder<'_>,
    kind: &InstructionKind,
    values: &HashMap<ValueId, ClifValue>,
) -> Result<Option<(ClifValue, ClifValue)>, LowerError> {
    let result = match kind {
        InstructionKind::AddChecked { lhs, rhs } => Some(builder.ins().sadd_overflow(
            lookup(values, *lhs)?,
            lookup(values, *rhs)?,
        )),
        InstructionKind::SubChecked { lhs, rhs } => Some(builder.ins().ssub_overflow(
            lookup(values, *lhs)?,
            lookup(values, *rhs)?,
        )),
        InstructionKind::MulChecked { lhs, rhs } => Some(builder.ins().smul_overflow(
            lookup(values, *lhs)?,
            lookup(values, *rhs)?,
        )),
        InstructionKind::NegChecked { value } => {
            let zero = builder.ins().iconst(types::I64, 0);
            Some(builder.ins().ssub_overflow(zero, lookup(values, *value)?))
        }
        _ => None,
    };
    Ok(result)
}

fn lower_block(
    builder: &mut FunctionBuilder<'_>,
    block: &BasicBlock,
    lowered_blocks: &HashMap<BlockId, ClifBlock>,
    overflow_block: ClifBlock,
) -> Result<(), LowerError> {
    let current_block = lookup_block(lowered_blocks, block.id)?;
    builder.switch_to_block(current_block);

    let block_params = builder.block_params(current_block);
    let mut output_ptr = *block_params.first().ok_or_else(|| {
        LowerError::InvalidIr(format!("block {} has no output pointer parameter", block.id.0))
    })?;

    let mut values: HashMap<ValueId, ClifValue> = HashMap::new();
    let mut value_types: HashMap<ValueId, ValueType> = HashMap::new();
    let mut ordered_values: Vec<ValueId> = Vec::new();

    if block_params.len() != block.params.len() + 1 {
        return Err(LowerError::InvalidIr(format!(
            "lowered block {} has an unexpected parameter count",
            block.id.0
        )));
    }

    for (param, lowered) in block.params.iter().zip(block_params.iter().skip(1)) {
        values.insert(param.value, *lowered);
        value_types.insert(param.value, param.ty);
        ordered_values.push(param.value);
    }

    for instruction in &block.instructions {
        if let Some((result, overflow)) =
            lower_checked_instruction(builder, &instruction.kind, &values)?
        {
            values.insert(instruction.result, result);
            value_types.insert(instruction.result, ValueType::I64);
            ordered_values.push(instruction.result);

            let continuation = builder.create_block();
            let continuation_ptr = builder.append_block_param(continuation, types::I64);
            let mut continuation_values = HashMap::with_capacity(ordered_values.len());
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

        let (result, result_type) =
            lower_instruction(builder, &instruction.kind, &values)?;
        values.insert(instruction.result, result);
        value_types.insert(instruction.result, result_type);
        ordered_values.push(instruction.result);
    }

    match block
        .terminator
        .as_ref()
        .ok_or_else(|| LowerError::InvalidIr(format!("block {} has no terminator", block.id.0)))?
    {
        Terminator::Jump { target, args } => {
            let args = edge_arguments(output_ptr, args, &values)?;
            builder
                .ins()
                .jump(lookup_block(lowered_blocks, *target)?, &args);
        }
        Terminator::BranchBool {
            condition,
            then_target,
            then_args,
            else_target,
            else_args,
        } => {
            let then_args = edge_arguments(output_ptr, then_args, &values)?;
            let else_args = edge_arguments(output_ptr, else_args, &values)?;
            builder.ins().brif(
                lookup(&values, *condition)?,
                lookup_block(lowered_blocks, *then_target)?,
                &then_args,
                lookup_block(lowered_blocks, *else_target)?,
                &else_args,
            );
        }
        Terminator::Return { value } => {
            if let Some(result_id) = value {
                let result = lookup(&values, *result_id)?;
                match block_result_type(block, result_id, &value_types)? {
                    ValueType::I64 => {
                        builder.ins().store(MemFlagsData::new(), result, output_ptr, 0);
                    }
                    ValueType::Bool => {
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
        }
    }

    Ok(())
}

fn block_result_type(
    _block: &BasicBlock,
    result_id: &ValueId,
    value_types: &HashMap<ValueId, ValueType>,
) -> Result<ValueType, LowerError> {
    value_types
        .get(result_id)
        .copied()
        .ok_or_else(|| LowerError::InvalidIr(format!("missing result type for value {}", result_id.0)))
}

/// Lower the verified target-independent IR to an isolated C-ABI function:
/// i32 fn(i64 *output). Status 13 means arithmetic overflow; status 14 rejects a null output pointer.
/// Every non-entry IR block receives the output pointer followed by its IR
/// block parameters. Control-flow edges explicitly forward those arguments.
pub fn define_function(
    module: &mut ObjectModule,
    source: &ThangixFunction,
    symbol: &str,
) -> Result<(), LowerError> {
    source
        .verify()
        .map_err(|error| LowerError::InvalidIr(error.to_string()))?;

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
        let abi_entry = builder.create_block();
        builder.append_block_params_for_function_params(abi_entry);
        let function_entry = builder.create_block();
        let function_output_ptr = builder.append_block_param(function_entry, types::I64);
        let invalid_argument_block = builder.create_block();
        let mut lowered_blocks = HashMap::with_capacity(source.blocks.len());

        // Keep the function ABI entry separate from the IR entry. Every IR
        // block then has the same hidden output-pointer parameter convention,
        // including a valid IR backedge to the declared entry block.
        for block in &source.blocks {
            let lowered = builder.create_block();
            builder.append_block_param(lowered, types::I64);
            for param in &block.params {
                builder.append_block_param(lowered, clif_type(param.ty)?);
            }
            lowered_blocks.insert(block.id, lowered);
        }

        let overflow_block = builder.create_block();
        builder.switch_to_block(abi_entry);
        builder.ensure_inserted_block();
        let output_ptr = builder.block_params(abi_entry)[0];
        let null_pointer = builder.ins().iconst(types::I64, 0);
        let is_null = builder.ins().icmp(IntCC::Equal, output_ptr, null_pointer);
        builder.ins().brif(
            is_null,
            invalid_argument_block,
            &[],
            function_entry,
            &[BlockArg::Value(output_ptr)],
        );

        builder.switch_to_block(function_entry);
        let entry_args = [BlockArg::Value(function_output_ptr)];
        builder
            .ins()
            .jump(lookup_block(&lowered_blocks, source.entry)?, &entry_args);

        let entry = source
            .blocks
            .iter()
            .find(|block| block.id == source.entry)
            .ok_or_else(|| LowerError::InvalidIr("entry block is missing".to_owned()))?;
        lower_block(&mut builder, entry, &lowered_blocks, overflow_block)?;

        for block in source.blocks.iter().filter(|block| block.id != source.entry) {
            lower_block(&mut builder, block, &lowered_blocks, overflow_block)?;
        }

        // Fill the overflow block only after all source blocks and internal
        // continuation blocks have been terminated.
        builder.switch_to_block(overflow_block);
        let overflow_status =
            builder
                .ins()
                .iconst(types::I32, EXEC_STATUS_ARITHMETIC_OVERFLOW);
        builder.ins().return_(&[overflow_status]);

        builder.switch_to_block(invalid_argument_block);
        let invalid_argument_status =
            builder.ins().iconst(types::I32, EXEC_STATUS_INVALID_ARGUMENT);
        builder.ins().return_(&[invalid_argument_status]);

        builder.seal_all_blocks();
        builder.finalize(module.target_config());
    }

    module
        .define_function(function_id, &mut context)
        .map_err(|error| LowerError::InvalidIr(format!("{error:?}")))?;
    Ok(())
}
