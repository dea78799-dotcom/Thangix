//! Target-independent, typed SSA-style intermediate representation for native compilation.
//!
//! This module has no code-generator dependency. It verifies all definitions,
//! operand types, control-flow edges and reachability before a backend may consume IR.

use std::collections::{HashMap, HashSet, VecDeque};
use std::fmt;

pub const MAX_IR_BLOCKS: usize = 65_536;
pub const MAX_IR_INSTRUCTIONS: usize = 1_000_000;
pub const MAX_IR_VALUES: usize = 1_000_000;
pub const MAX_IR_BLOCK_PARAMS: usize = 65_536;
pub const MAX_IR_FUNCTION_PARAMS: usize = 65_536;
pub const MAX_IR_FUNCTIONS: usize = 65_536;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct ValueId(pub u32);

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct BlockId(pub u32);

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct FunctionId(pub u32);

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FunctionSignature {
    pub params: Vec<ValueType>,
    pub result_type: ValueType,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum ValueType {
    I64,
    Bool,
    Unit,
}

impl fmt::Display for ValueType {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::I64 => f.write_str("i64"),
            Self::Bool => f.write_str("bool"),
            Self::Unit => f.write_str("unit"),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum IntCompare {
    Lt,
    Le,
    Gt,
    Ge,
}

impl fmt::Display for IntCompare {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Lt => f.write_str("lt"),
            Self::Le => f.write_str("le"),
            Self::Gt => f.write_str("gt"),
            Self::Ge => f.write_str("ge"),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum InstructionKind {
    FunctionParam {
        index: u32,
    },
    Call {
        function: FunctionId,
        args: Vec<ValueId>,
        signature: FunctionSignature,
    },
    ConstI64(i64),
    ConstBool(bool),
    AddChecked {
        lhs: ValueId,
        rhs: ValueId,
    },
    SubChecked {
        lhs: ValueId,
        rhs: ValueId,
    },
    MulChecked {
        lhs: ValueId,
        rhs: ValueId,
    },
    NegChecked {
        value: ValueId,
    },
    EqI64 {
        lhs: ValueId,
        rhs: ValueId,
    },
    EqBool {
        lhs: ValueId,
        rhs: ValueId,
    },
    CompareI64 {
        op: IntCompare,
        lhs: ValueId,
        rhs: ValueId,
    },
    NotBool {
        value: ValueId,
    },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Instruction {
    pub result: ValueId,
    pub kind: InstructionKind,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct BlockParam {
    pub value: ValueId,
    pub ty: ValueType,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Terminator {
    Jump {
        target: BlockId,
        args: Vec<ValueId>,
    },
    BranchBool {
        condition: ValueId,
        then_target: BlockId,
        then_args: Vec<ValueId>,
        else_target: BlockId,
        else_args: Vec<ValueId>,
    },
    Return {
        value: Option<ValueId>,
    },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BasicBlock {
    pub id: BlockId,
    pub params: Vec<BlockParam>,
    pub instructions: Vec<Instruction>,
    pub terminator: Option<Terminator>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Function {
    pub params: Vec<ValueType>,
    pub entry: BlockId,
    pub result_type: ValueType,
    pub blocks: Vec<BasicBlock>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Module {
    pub functions: Vec<Function>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ModuleVerifyError {
    EmptyModule,
    TooManyFunctions,
    RecursiveCallCycle,
    InvalidFunction {
        function: FunctionId,
        error: VerifyError,
    },
    InvalidCallTarget {
        caller: FunctionId,
        target: FunctionId,
    },
    CallSignatureMismatch {
        caller: FunctionId,
        target: FunctionId,
    },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum VerifyError {
    EmptyFunction,
    TooManyBlocks,
    TooManyInstructions,
    TooManyValues,
    TooManyBlockParams,
    TooManyFunctionParams,
    InvalidFunctionParameterType {
        index: usize,
    },
    InvalidFunctionParameterIndex(u32),
    InvalidCallArgumentCount {
        expected: usize,
        actual: usize,
    },
    DuplicateBlock(BlockId),
    MissingEntryBlock(BlockId),
    EntryBlockHasParameters,
    DuplicateValue(ValueId),
    UndefinedValue(ValueId),
    TypeMismatch {
        value: ValueId,
        expected: ValueType,
        actual: ValueType,
    },
    UnitValueNotAllowed(ValueId),
    MissingTerminator(BlockId),
    MissingTarget(BlockId),
    InvalidBlockArgumentCount {
        target: BlockId,
        expected: usize,
        actual: usize,
    },
    InvalidReturnType {
        expected: ValueType,
        actual: Option<ValueType>,
    },
    UnreachableBlock(BlockId),
}

impl fmt::Display for VerifyError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for VerifyError {}

impl Module {
    /// Verify every function and every direct-call edge before code generation.
    pub fn verify(&self) -> Result<(), ModuleVerifyError> {
        if self.functions.is_empty() {
            return Err(ModuleVerifyError::EmptyModule);
        }
        if self.functions.len() > MAX_IR_FUNCTIONS {
            return Err(ModuleVerifyError::TooManyFunctions);
        }
        for (index, function) in self.functions.iter().enumerate() {
            let id = FunctionId(index as u32);
            function
                .verify()
                .map_err(|error| ModuleVerifyError::InvalidFunction {
                    function: id,
                    error,
                })?;
        }
        let mut callees = vec![Vec::new(); self.functions.len()];
        for (caller_index, caller) in self.functions.iter().enumerate() {
            let caller_id = FunctionId(caller_index as u32);
            for instruction in caller.blocks.iter().flat_map(|block| &block.instructions) {
                if let InstructionKind::Call {
                    function,
                    signature,
                    ..
                } = &instruction.kind
                {
                    let callee = self.functions.get(function.0 as usize).ok_or(
                        ModuleVerifyError::InvalidCallTarget {
                            caller: caller_id,
                            target: *function,
                        },
                    )?;
                    if callee.params != signature.params
                        || callee.result_type != signature.result_type
                    {
                        return Err(ModuleVerifyError::CallSignatureMismatch {
                            caller: caller_id,
                            target: *function,
                        });
                    }
                    callees[caller_index].push(function.0 as usize);
                }
            }
        }

        // V1 deliberately rejects recursion to keep stack use statically bounded.
        if has_recursive_call_cycle(&callees) {
            return Err(ModuleVerifyError::RecursiveCallCycle);
        }
        Ok(())
    }

    pub fn signature(&self, id: FunctionId) -> Option<FunctionSignature> {
        self.functions
            .get(id.0 as usize)
            .map(|function| FunctionSignature {
                params: function.params.clone(),
                result_type: function.result_type,
            })
    }
}

/// Detect call cycles in O(V + E) time using Kahn's topological traversal.
fn has_recursive_call_cycle(callees: &[Vec<usize>]) -> bool {
    let mut indegree = vec![0_usize; callees.len()];
    for targets in callees {
        for &target in targets {
            indegree[target] += 1;
        }
    }

    let mut ready = VecDeque::new();
    for (index, degree) in indegree.iter().enumerate() {
        if *degree == 0 {
            ready.push_back(index);
        }
    }

    let mut visited = 0_usize;
    while let Some(function) = ready.pop_front() {
        visited += 1;
        for &target in &callees[function] {
            indegree[target] -= 1;
            if indegree[target] == 0 {
                ready.push_back(target);
            }
        }
    }

    visited != callees.len()
}

impl Function {
    /// Verify the complete function before it is passed to a machine-code backend.
    ///
    /// Computed values are block-local and must cross CFG edges through target
    /// block parameters. Immutable function parameters are explicit inputs and
    /// may be referenced from any block through FunctionParam instructions.
    pub fn verify(&self) -> Result<(), VerifyError> {
        if self.blocks.is_empty() {
            return Err(VerifyError::EmptyFunction);
        }
        if self.blocks.len() > MAX_IR_BLOCKS {
            return Err(VerifyError::TooManyBlocks);
        }
        if self.params.len() > MAX_IR_FUNCTION_PARAMS {
            return Err(VerifyError::TooManyFunctionParams);
        }
        for (index, ty) in self.params.iter().enumerate() {
            if *ty == ValueType::Unit {
                return Err(VerifyError::InvalidFunctionParameterType { index });
            }
        }

        let mut blocks = HashMap::with_capacity(self.blocks.len());
        for block in &self.blocks {
            if blocks.insert(block.id, block).is_some() {
                return Err(VerifyError::DuplicateBlock(block.id));
            }
        }

        if !blocks.contains_key(&self.entry) {
            return Err(VerifyError::MissingEntryBlock(self.entry));
        }
        let entry = blocks.get(&self.entry).expect("entry was checked");
        if !entry.params.is_empty() {
            return Err(VerifyError::EntryBlockHasParameters);
        }

        let mut global_values = HashSet::new();
        let mut instruction_count = 0_usize;
        let mut value_count = 0_usize;
        let mut parameter_count = 0_usize;
        let mut successors: HashMap<BlockId, Vec<BlockId>> =
            HashMap::with_capacity(self.blocks.len());

        for block in &self.blocks {
            parameter_count = parameter_count
                .checked_add(block.params.len())
                .ok_or(VerifyError::TooManyBlockParams)?;
            if parameter_count > MAX_IR_BLOCK_PARAMS {
                return Err(VerifyError::TooManyBlockParams);
            }

            instruction_count = instruction_count
                .checked_add(block.instructions.len())
                .ok_or(VerifyError::TooManyInstructions)?;
            if instruction_count > MAX_IR_INSTRUCTIONS {
                return Err(VerifyError::TooManyInstructions);
            }

            let mut local_values =
                HashMap::with_capacity(block.params.len().saturating_add(block.instructions.len()));

            for param in &block.params {
                if param.ty == ValueType::Unit {
                    return Err(VerifyError::UnitValueNotAllowed(param.value));
                }
                define_value(
                    param.value,
                    param.ty,
                    &mut local_values,
                    &mut global_values,
                    &mut value_count,
                )?;
            }

            for instruction in &block.instructions {
                let result_type =
                    instruction_result_type(&instruction.kind, &local_values, &self.params)?;
                define_value(
                    instruction.result,
                    result_type,
                    &mut local_values,
                    &mut global_values,
                    &mut value_count,
                )?;
            }

            let terminator = block
                .terminator
                .as_ref()
                .ok_or(VerifyError::MissingTerminator(block.id))?;

            let mut block_successors = Vec::with_capacity(2);
            match terminator {
                Terminator::Jump { target, args } => {
                    verify_edge(*target, args, &local_values, &blocks)?;
                    block_successors.push(*target);
                }
                Terminator::BranchBool {
                    condition,
                    then_target,
                    then_args,
                    else_target,
                    else_args,
                } => {
                    require_type(*condition, ValueType::Bool, &local_values)?;
                    verify_edge(*then_target, then_args, &local_values, &blocks)?;
                    verify_edge(*else_target, else_args, &local_values, &blocks)?;
                    block_successors.push(*then_target);
                    block_successors.push(*else_target);
                }
                Terminator::Return { value } => match (self.result_type, value) {
                    (ValueType::Unit, None) => {}
                    (ValueType::Unit, Some(value)) => {
                        let actual = lookup_type(*value, &local_values)?;
                        return Err(VerifyError::InvalidReturnType {
                            expected: ValueType::Unit,
                            actual: Some(actual),
                        });
                    }
                    (expected, Some(value)) => {
                        require_type(*value, expected, &local_values)?;
                    }
                    (expected, None) => {
                        return Err(VerifyError::InvalidReturnType {
                            expected,
                            actual: None,
                        });
                    }
                },
            }
            successors.insert(block.id, block_successors);
        }

        let mut reachable = HashSet::with_capacity(self.blocks.len());
        let mut pending = VecDeque::new();
        pending.push_back(self.entry);
        while let Some(block_id) = pending.pop_front() {
            if !reachable.insert(block_id) {
                continue;
            }
            if let Some(targets) = successors.get(&block_id) {
                pending.extend(targets.iter().copied());
            }
        }

        for block in &self.blocks {
            if !reachable.contains(&block.id) {
                return Err(VerifyError::UnreachableBlock(block.id));
            }
        }

        Ok(())
    }
}

fn define_value(
    value: ValueId,
    ty: ValueType,
    local_values: &mut HashMap<ValueId, ValueType>,
    global_values: &mut HashSet<ValueId>,
    value_count: &mut usize,
) -> Result<(), VerifyError> {
    if !global_values.insert(value) {
        return Err(VerifyError::DuplicateValue(value));
    }
    *value_count = value_count
        .checked_add(1)
        .ok_or(VerifyError::TooManyValues)?;
    if *value_count > MAX_IR_VALUES {
        return Err(VerifyError::TooManyValues);
    }
    local_values.insert(value, ty);
    Ok(())
}

fn lookup_type(
    value: ValueId,
    local_values: &HashMap<ValueId, ValueType>,
) -> Result<ValueType, VerifyError> {
    local_values
        .get(&value)
        .copied()
        .ok_or(VerifyError::UndefinedValue(value))
}

fn require_type(
    value: ValueId,
    expected: ValueType,
    local_values: &HashMap<ValueId, ValueType>,
) -> Result<(), VerifyError> {
    let actual = lookup_type(value, local_values)?;
    if actual != expected {
        return Err(VerifyError::TypeMismatch {
            value,
            expected,
            actual,
        });
    }
    Ok(())
}

fn require_pair(
    lhs: ValueId,
    rhs: ValueId,
    expected: ValueType,
    local_values: &HashMap<ValueId, ValueType>,
) -> Result<(), VerifyError> {
    require_type(lhs, expected, local_values)?;
    require_type(rhs, expected, local_values)
}

fn instruction_result_type(
    kind: &InstructionKind,
    values: &HashMap<ValueId, ValueType>,
    function_params: &[ValueType],
) -> Result<ValueType, VerifyError> {
    match kind {
        InstructionKind::FunctionParam { index } => function_params
            .get(*index as usize)
            .copied()
            .ok_or(VerifyError::InvalidFunctionParameterIndex(*index)),
        InstructionKind::Call {
            args, signature, ..
        } => {
            if args.len() != signature.params.len() {
                return Err(VerifyError::InvalidCallArgumentCount {
                    expected: signature.params.len(),
                    actual: args.len(),
                });
            }
            for (argument, expected) in args.iter().zip(&signature.params) {
                require_type(*argument, *expected, values)?;
            }
            Ok(signature.result_type)
        }
        InstructionKind::ConstI64(_) => Ok(ValueType::I64),
        InstructionKind::ConstBool(_) => Ok(ValueType::Bool),
        InstructionKind::AddChecked { lhs, rhs }
        | InstructionKind::SubChecked { lhs, rhs }
        | InstructionKind::MulChecked { lhs, rhs } => {
            require_pair(*lhs, *rhs, ValueType::I64, values)?;
            Ok(ValueType::I64)
        }
        InstructionKind::NegChecked { value } => {
            require_type(*value, ValueType::I64, values)?;
            Ok(ValueType::I64)
        }
        InstructionKind::EqI64 { lhs, rhs } => {
            require_pair(*lhs, *rhs, ValueType::I64, values)?;
            Ok(ValueType::Bool)
        }
        InstructionKind::EqBool { lhs, rhs } => {
            require_pair(*lhs, *rhs, ValueType::Bool, values)?;
            Ok(ValueType::Bool)
        }
        InstructionKind::CompareI64 { lhs, rhs, .. } => {
            require_pair(*lhs, *rhs, ValueType::I64, values)?;
            Ok(ValueType::Bool)
        }
        InstructionKind::NotBool { value } => {
            require_type(*value, ValueType::Bool, values)?;
            Ok(ValueType::Bool)
        }
    }
}

fn verify_edge(
    target: BlockId,
    args: &[ValueId],
    source_values: &HashMap<ValueId, ValueType>,
    blocks: &HashMap<BlockId, &BasicBlock>,
) -> Result<(), VerifyError> {
    let target_block = blocks
        .get(&target)
        .ok_or(VerifyError::MissingTarget(target))?;
    if args.len() != target_block.params.len() {
        return Err(VerifyError::InvalidBlockArgumentCount {
            target,
            expected: target_block.params.len(),
            actual: args.len(),
        });
    }
    for (arg, param) in args.iter().zip(&target_block.params) {
        require_type(*arg, param.ty, source_values)?;
    }
    Ok(())
}

impl fmt::Display for InstructionKind {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::FunctionParam { index } => write!(f, "function_param {index}"),
            Self::Call { function, args, .. } => {
                write!(f, "call function{}", function.0)?;
                write_args(f, args)
            }
            Self::ConstI64(value) => write!(f, "const_i64 {value}"),
            Self::ConstBool(value) => write!(f, "const_bool {value}"),
            Self::AddChecked { lhs, rhs } => write!(f, "add_checked %{}, %{}", lhs.0, rhs.0),
            Self::SubChecked { lhs, rhs } => write!(f, "sub_checked %{}, %{}", lhs.0, rhs.0),
            Self::MulChecked { lhs, rhs } => write!(f, "mul_checked %{}, %{}", lhs.0, rhs.0),
            Self::NegChecked { value } => write!(f, "neg_checked %{}", value.0),
            Self::EqI64 { lhs, rhs } => write!(f, "eq_i64 %{}, %{}", lhs.0, rhs.0),
            Self::EqBool { lhs, rhs } => write!(f, "eq_bool %{}, %{}", lhs.0, rhs.0),
            Self::CompareI64 { op, lhs, rhs } => {
                write!(f, "{}_i64 %{}, %{}", op, lhs.0, rhs.0)
            }
            Self::NotBool { value } => write!(f, "not_bool %{}", value.0),
        }
    }
}

impl fmt::Display for Function {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.params.is_empty() {
            writeln!(f, "fn -> {} {{", self.result_type)?;
        } else {
            f.write_str("fn(")?;
            for (index, ty) in self.params.iter().enumerate() {
                if index != 0 {
                    f.write_str(", ")?;
                }
                write!(f, "{ty}")?;
            }
            writeln!(f, ") -> {} {{", self.result_type)?;
        }
        for block in &self.blocks {
            write!(f, "  block{}(", block.id.0)?;
            for (index, param) in block.params.iter().enumerate() {
                if index != 0 {
                    f.write_str(", ")?;
                }
                write!(f, "%{}: {}", param.value.0, param.ty)?;
            }
            writeln!(f, "):")?;

            for instruction in &block.instructions {
                writeln!(f, "    %{} = {}", instruction.result.0, instruction.kind)?;
            }

            match block.terminator.as_ref() {
                Some(Terminator::Jump { target, args }) => {
                    write!(f, "    jump block{}", target.0)?;
                    write_args(f, args)?;
                    writeln!(f)?;
                }
                Some(Terminator::BranchBool {
                    condition,
                    then_target,
                    then_args,
                    else_target,
                    else_args,
                }) => {
                    write!(
                        f,
                        "    branch_bool %{}, block{}",
                        condition.0, then_target.0
                    )?;
                    write_args(f, then_args)?;
                    write!(f, ", block{}", else_target.0)?;
                    write_args(f, else_args)?;
                    writeln!(f)?;
                }
                Some(Terminator::Return { value: Some(value) }) => {
                    writeln!(f, "    return %{}", value.0)?;
                }
                Some(Terminator::Return { value: None }) => {
                    writeln!(f, "    return")?;
                }
                None => writeln!(f, "    <missing terminator>")?,
            }
        }
        f.write_str("}")
    }
}

fn write_args(f: &mut fmt::Formatter<'_>, args: &[ValueId]) -> fmt::Result {
    f.write_str("(")?;
    for (index, arg) in args.iter().enumerate() {
        if index != 0 {
            f.write_str(", ")?;
        }
        write!(f, "%{}", arg.0)?;
    }
    f.write_str(")")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn block(id: u32, instructions: Vec<Instruction>, terminator: Terminator) -> BasicBlock {
        BasicBlock {
            id: BlockId(id),
            params: Vec::new(),
            instructions,
            terminator: Some(terminator),
        }
    }

    fn add_function() -> Function {
        Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![block(
                0,
                vec![
                    Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstI64(20),
                    },
                    Instruction {
                        result: ValueId(1),
                        kind: InstructionKind::ConstI64(22),
                    },
                    Instruction {
                        result: ValueId(2),
                        kind: InstructionKind::AddChecked {
                            lhs: ValueId(0),
                            rhs: ValueId(1),
                        },
                    },
                ],
                Terminator::Return {
                    value: Some(ValueId(2)),
                },
            )],
        }
    }

    #[test]
    fn verifies_checked_integer_expression() {
        assert_eq!(add_function().verify(), Ok(()));
    }

    #[test]
    fn verifies_boolean_equality_and_comparison() {
        let function = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::Bool,
            blocks: vec![block(
                0,
                vec![
                    Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstBool(true),
                    },
                    Instruction {
                        result: ValueId(1),
                        kind: InstructionKind::ConstBool(false),
                    },
                    Instruction {
                        result: ValueId(2),
                        kind: InstructionKind::EqBool {
                            lhs: ValueId(0),
                            rhs: ValueId(1),
                        },
                    },
                ],
                Terminator::Return {
                    value: Some(ValueId(2)),
                },
            )],
        };
        assert_eq!(function.verify(), Ok(()));
    }

    #[test]
    fn verifies_branch_edges_and_block_parameters() {
        let function = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![
                BasicBlock {
                    id: BlockId(0),
                    params: Vec::new(),
                    instructions: vec![
                        Instruction {
                            result: ValueId(0),
                            kind: InstructionKind::ConstBool(true),
                        },
                        Instruction {
                            result: ValueId(1),
                            kind: InstructionKind::ConstI64(7),
                        },
                    ],
                    terminator: Some(Terminator::BranchBool {
                        condition: ValueId(0),
                        then_target: BlockId(1),
                        then_args: vec![ValueId(1)],
                        else_target: BlockId(2),
                        else_args: vec![ValueId(1)],
                    }),
                },
                BasicBlock {
                    id: BlockId(1),
                    params: vec![BlockParam {
                        value: ValueId(2),
                        ty: ValueType::I64,
                    }],
                    instructions: Vec::new(),
                    terminator: Some(Terminator::Jump {
                        target: BlockId(3),
                        args: vec![ValueId(2)],
                    }),
                },
                BasicBlock {
                    id: BlockId(2),
                    params: vec![BlockParam {
                        value: ValueId(3),
                        ty: ValueType::I64,
                    }],
                    instructions: Vec::new(),
                    terminator: Some(Terminator::Jump {
                        target: BlockId(3),
                        args: vec![ValueId(3)],
                    }),
                },
                BasicBlock {
                    id: BlockId(3),
                    params: vec![BlockParam {
                        value: ValueId(4),
                        ty: ValueType::I64,
                    }],
                    instructions: Vec::new(),
                    terminator: Some(Terminator::Return {
                        value: Some(ValueId(4)),
                    }),
                },
            ],
        };
        assert_eq!(function.verify(), Ok(()));
    }

    #[test]
    fn rejects_duplicate_blocks_and_values() {
        let mut function = add_function();
        function.blocks.push(function.blocks[0].clone());
        assert!(matches!(
            function.verify(),
            Err(VerifyError::DuplicateBlock(BlockId(0)))
        ));

        let mut function = add_function();
        function.blocks[0].instructions[1].result = ValueId(0);
        assert!(matches!(
            function.verify(),
            Err(VerifyError::DuplicateValue(ValueId(0)))
        ));
    }

    #[test]
    fn rejects_undefined_and_mistyped_operands() {
        let mut function = add_function();
        function.blocks[0].instructions[2].kind = InstructionKind::AddChecked {
            lhs: ValueId(0),
            rhs: ValueId(99),
        };
        assert!(matches!(
            function.verify(),
            Err(VerifyError::UndefinedValue(ValueId(99)))
        ));

        let mut function = add_function();
        function.blocks[0].instructions[2].kind = InstructionKind::AddChecked {
            lhs: ValueId(0),
            rhs: ValueId(0),
        };
        function.blocks[0].instructions[0].kind = InstructionKind::ConstBool(true);
        assert!(matches!(
            function.verify(),
            Err(VerifyError::TypeMismatch {
                value: ValueId(0),
                expected: ValueType::I64,
                actual: ValueType::Bool
            })
        ));
    }

    #[test]
    fn rejects_invalid_branch_edges_and_unreachable_blocks() {
        let mut function = add_function();
        function.blocks[0].terminator = Some(Terminator::Jump {
            target: BlockId(99),
            args: Vec::new(),
        });
        assert_eq!(
            function.verify(),
            Err(VerifyError::MissingTarget(BlockId(99)))
        );

        let mut function = add_function();
        function.blocks.push(block(
            1,
            vec![Instruction {
                result: ValueId(3),
                kind: InstructionKind::ConstI64(0),
            }],
            Terminator::Return {
                value: Some(ValueId(3)),
            },
        ));
        assert_eq!(
            function.verify(),
            Err(VerifyError::UnreachableBlock(BlockId(1)))
        );

        let mut function = add_function();
        function.blocks[0].terminator = Some(Terminator::Return { value: None });
        assert_eq!(
            function.verify(),
            Err(VerifyError::InvalidReturnType {
                expected: ValueType::I64,
                actual: None
            })
        );
    }

    #[test]
    fn rejects_mismatched_block_argument_count() {
        let function = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![
                BasicBlock {
                    id: BlockId(0),
                    params: Vec::new(),
                    instructions: vec![Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstI64(5),
                    }],
                    terminator: Some(Terminator::Jump {
                        target: BlockId(1),
                        args: Vec::new(),
                    }),
                },
                BasicBlock {
                    id: BlockId(1),
                    params: vec![BlockParam {
                        value: ValueId(1),
                        ty: ValueType::I64,
                    }],
                    instructions: Vec::new(),
                    terminator: Some(Terminator::Return {
                        value: Some(ValueId(1)),
                    }),
                },
            ],
        };
        assert_eq!(
            function.verify(),
            Err(VerifyError::InvalidBlockArgumentCount {
                target: BlockId(1),
                expected: 1,
                actual: 0
            })
        );
    }

    #[test]
    fn rejects_missing_terminators_and_bad_return_types() {
        let mut function = add_function();
        function.blocks[0].terminator = None;
        assert_eq!(
            function.verify(),
            Err(VerifyError::MissingTerminator(BlockId(0)))
        );

        let mut function = add_function();
        function.result_type = ValueType::Bool;
        assert!(matches!(
            function.verify(),
            Err(VerifyError::TypeMismatch {
                value: ValueId(2),
                expected: ValueType::Bool,
                actual: ValueType::I64
            })
        ));
    }

    #[test]
    fn verifies_typed_function_parameters_and_rejects_bad_indices() {
        let function = Function {
            params: vec![ValueType::I64, ValueType::Bool],
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![block(
                0,
                vec![
                    Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::FunctionParam { index: 0 },
                    },
                    Instruction {
                        result: ValueId(1),
                        kind: InstructionKind::FunctionParam { index: 1 },
                    },
                    Instruction {
                        result: ValueId(2),
                        kind: InstructionKind::ConstI64(1),
                    },
                    Instruction {
                        result: ValueId(3),
                        kind: InstructionKind::AddChecked {
                            lhs: ValueId(0),
                            rhs: ValueId(2),
                        },
                    },
                ],
                Terminator::Return {
                    value: Some(ValueId(3)),
                },
            )],
        };
        assert_eq!(function.verify(), Ok(()));

        let mut invalid = function.clone();
        invalid.blocks[0].instructions[0].kind = InstructionKind::FunctionParam { index: 2 };
        assert_eq!(
            invalid.verify(),
            Err(VerifyError::InvalidFunctionParameterIndex(2))
        );

        let mut unit_parameter = function;
        unit_parameter.params[0] = ValueType::Unit;
        assert_eq!(
            unit_parameter.verify(),
            Err(VerifyError::InvalidFunctionParameterType { index: 0 })
        );
    }

    #[test]
    fn verifies_direct_call_signatures_and_rejects_mismatches() {
        let callee = Function {
            params: vec![ValueType::I64, ValueType::Bool],
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![block(
                0,
                vec![
                    Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::FunctionParam { index: 0 },
                    },
                    Instruction {
                        result: ValueId(1),
                        kind: InstructionKind::ConstI64(1),
                    },
                    Instruction {
                        result: ValueId(2),
                        kind: InstructionKind::AddChecked {
                            lhs: ValueId(0),
                            rhs: ValueId(1),
                        },
                    },
                ],
                Terminator::Return {
                    value: Some(ValueId(2)),
                },
            )],
        };
        let signature = FunctionSignature {
            params: vec![ValueType::I64, ValueType::Bool],
            result_type: ValueType::I64,
        };
        let caller = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![block(
                0,
                vec![
                    Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstI64(41),
                    },
                    Instruction {
                        result: ValueId(1),
                        kind: InstructionKind::ConstBool(true),
                    },
                    Instruction {
                        result: ValueId(2),
                        kind: InstructionKind::Call {
                            function: FunctionId(1),
                            args: vec![ValueId(0), ValueId(1)],
                            signature: signature.clone(),
                        },
                    },
                ],
                Terminator::Return {
                    value: Some(ValueId(2)),
                },
            )],
        };
        let module = Module {
            functions: vec![caller.clone(), callee],
        };
        assert_eq!(module.verify(), Ok(()));
        assert_eq!(module.signature(FunctionId(1)), Some(signature));

        let mut wrong_signature = caller;
        wrong_signature.blocks[0].instructions[1].kind = InstructionKind::ConstI64(7);
        if let InstructionKind::Call { signature, .. } =
            &mut wrong_signature.blocks[0].instructions[2].kind
        {
            signature.params[1] = ValueType::I64;
        }
        assert_eq!(
            Module {
                functions: vec![wrong_signature, module.functions[1].clone()],
            }
            .verify(),
            Err(ModuleVerifyError::CallSignatureMismatch {
                caller: FunctionId(0),
                target: FunctionId(1),
            })
        );
    }

    #[test]
    fn rejects_recursive_call_cycles() {
        let recursive = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![block(
                0,
                vec![Instruction {
                    result: ValueId(0),
                    kind: InstructionKind::Call {
                        function: FunctionId(0),
                        args: Vec::new(),
                        signature: FunctionSignature {
                            params: Vec::new(),
                            result_type: ValueType::I64,
                        },
                    },
                }],
                Terminator::Return {
                    value: Some(ValueId(0)),
                },
            )],
        };
        assert_eq!(
            Module {
                functions: vec![recursive],
            }
            .verify(),
            Err(ModuleVerifyError::RecursiveCallCycle)
        );
        assert_eq!(
            Module {
                functions: Vec::new()
            }
            .verify(),
            Err(ModuleVerifyError::EmptyModule)
        );
    }

    #[test]
    fn rejects_direct_calls_with_wrong_argument_types_and_targets() {
        let caller = Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![block(
                0,
                vec![
                    Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstBool(false),
                    },
                    Instruction {
                        result: ValueId(1),
                        kind: InstructionKind::Call {
                            function: FunctionId(7),
                            args: vec![ValueId(0)],
                            signature: FunctionSignature {
                                params: vec![ValueType::I64],
                                result_type: ValueType::I64,
                            },
                        },
                    },
                ],
                Terminator::Return {
                    value: Some(ValueId(1)),
                },
            )],
        };
        assert!(matches!(
            caller.verify(),
            Err(VerifyError::TypeMismatch { .. })
        ));

        let target_caller = Function {
            blocks: vec![block(
                0,
                vec![
                    Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstI64(1),
                    },
                    Instruction {
                        result: ValueId(1),
                        kind: InstructionKind::Call {
                            function: FunctionId(7),
                            args: vec![ValueId(0)],
                            signature: FunctionSignature {
                                params: vec![ValueType::I64],
                                result_type: ValueType::I64,
                            },
                        },
                    },
                ],
                Terminator::Return {
                    value: Some(ValueId(1)),
                },
            )],
            ..caller
        };
        assert_eq!(
            Module {
                functions: vec![target_caller],
            }
            .verify(),
            Err(ModuleVerifyError::InvalidCallTarget {
                caller: FunctionId(0),
                target: FunctionId(7),
            })
        );
    }

    #[test]
    fn formats_ir_deterministically() {
        assert_eq!(
            add_function().to_string(),
            "fn -> i64 {\n  block0():\n    %0 = const_i64 20\n    %1 = const_i64 22\n    %2 = add_checked %0, %1\n    return %2\n}"
        );
    }

    #[test]
    fn call_graph_cycle_detection_handles_duplicate_edges_and_disconnected_nodes() {
        let acyclic = vec![vec![1, 1], vec![], vec![]];
        assert!(!has_recursive_call_cycle(&acyclic));

        let cyclic = vec![vec![1], vec![0], vec![]];
        assert!(has_recursive_call_cycle(&cyclic));

        let self_recursive = vec![vec![0]];
        assert!(has_recursive_call_cycle(&self_recursive));
        assert!(!has_recursive_call_cycle(&[]));
    }

    #[test]
    fn call_graph_cycle_detection_handles_large_acyclic_chains() {
        let function_count = 8_192;
        let mut callees = vec![Vec::new(); function_count];
        for (caller, targets) in callees.iter_mut().enumerate().take(function_count - 1) {
            targets.push(caller + 1);
        }

        assert!(!has_recursive_call_cycle(&callees));
    }
}
