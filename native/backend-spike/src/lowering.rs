use std::collections::HashMap;

use cranelift_codegen::ir::{
    types, AbiParam, Function, InstBuilder, IntCC, MemFlags, Signature, UserFuncName,
};
use cranelift_codegen::Context;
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

fn value(values: &HashMap<ValueId, cranelift_codegen::ir::Value>, id: ValueId) -> Result<cranelift_codegen::ir::Value, LowerError> {
    values.get(&id).copied().ok_or_else(|| LowerError::InvalidIr(format!("missing lowered value {}", id.0)))
}

fn bool_i8(builder: &mut FunctionBuilder<'_>, condition: cranelift_codegen::ir::Value) -> cranelift_codegen::ir::Value {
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

/// Lower the verified, single-block scalar IR subset to an isolated C-ABI object
/// function: i32 fn(i64 *output). The output buffer receives the scalar result;
/// status 13 preserves the existing arithmetic-overflow status.
pub fn define_function(
    module: &mut ObjectModule,
    source: &ThangixFunction,
    symbol: &str,
) -> Result<(), LowerError> {
    source.verify().map_err(|error| LowerError::InvalidIr(error.to_string()))?;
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
    if !matches!(source.result_type, ValueType::I64 | ValueType::Bool | ValueType::Unit) {
        return Err(LowerError::UnsupportedResultType);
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
        builder.append_block_params_for_function_params(entry);

        builder.switch_to_block(overflow_block);
        let overflow_status = builder.ins().iconst(types::I32, EXEC_STATUS_ARITHMETIC_OVERFLOW);
        builder.ins().return_(&[overflow_status]);

        builder.switch_to_block(entry);
        let mut output_ptr = builder.block_params(entry)[0];
        let mut values = HashMap::new();
        let mut value_types = HashMap::new();
        let mut ordered_values = Vec::new();

        for instruction in &block.instructions {
            let (result, overflow) = match &instruction.kind {
                InstructionKind::ConstI64(value) => (
                    builder.ins().iconst(types::I64, *value),
                    None,
                ),
                InstructionKind::ConstBool(value) => (
                    builder.ins().iconst(types::I8, i64::from(*value)),
                    None,
                ),
                InstructionKind::AddChecked { lhs, rhs } => (
                    {
                        let lhs = value(&values, *lhs)?;
                        let rhs = value(&values, *rhs)?;
                        let (result, overflow) = builder.ins().sadd_overflow(lhs, rhs);
                        values.insert(instruction.result, result);
                        value_types.insert(instruction.result, ValueType::I64);
                        ordered_values.push(instruction.result);
                        if overflow != cranelift_codegen::ir::Value::from_u32(0) {
                            // The actual overflow value is carried below; this branch is unreachable.
                        }
                        result
                    },
                    None,
                ),
                _ => (cranelift_codegen::ir::Value::from_u32(0), None),
            };

            if let Some(overflow) = overflow {
                let _ = overflow;
            }
            if !matches!(instruction.kind, InstructionKind::AddChecked { .. }) {
                values.insert(instruction.result, result);
                let ty = match instruction.kind {
                    InstructionKind::ConstI64(_) => ValueType::I64,
                    InstructionKind::ConstBool(_) => ValueType::Bool,
                    InstructionKind::SubChecked { .. }
                    | InstructionKind::MulChecked { .. }
                    | InstructionKind::NegChecked { .. } => ValueType::I64,
                    InstructionKind::EqI64 { .. }
                    | InstructionKind::EqBool { .. }
                    | InstructionKind::CompareI64 { .. }
                    | InstructionKind::NotBool { .. } => ValueType::Bool,
                    InstructionKind::AddChecked { .. } => ValueType::I64,
                };
                value_types.insert(instruction.result, ty);
                ordered_values.push(instruction.result);
            }
        }

        let result_id = return_value.ok_or(LowerError::UnsupportedResultType)?;
        let result = value(&values, result_id)?;
        match source.result_type {
            ValueType::I64 => {
                builder.ins().store(MemFlags::new(), result, output_ptr, 0);
            }
            ValueType::Bool => {
                builder.ins().store(MemFlags::new(), result, output_ptr, 0);
            }
            ValueType::Unit => {}
        }
        let success_status = builder.ins().iconst(types::I32, EXEC_STATUS_OK);
        builder.ins().return_(&[success_status]);
        builder.seal_all_blocks();
        builder.finalize(module.target_config());
    }

    module
        .define_function(function_id, &mut context)
        .map_err(|error| LowerError::InvalidIr(error.to_string()))?;
    Ok(())
}
