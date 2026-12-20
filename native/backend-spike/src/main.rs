use std::error::Error;
use std::fs;
use std::path::PathBuf;

use cranelift_codegen::isa;
use cranelift_codegen::settings;
use cranelift_module::default_libcall_names;
use cranelift_object::{ObjectBuilder, ObjectModule};

#[path = "../../thangix-core/src/ir.rs"]
mod ir;
mod lowering;

const TARGET_TRIPLE: &str = "x86_64-unknown-linux-gnu";
const FUNCTION_NAME: &str = "thangix_spike_answer";

fn sample_ir() -> ir::Function {
    ir::Function {
        entry: ir::BlockId(0),
        result_type: ir::ValueType::I64,
        blocks: vec![ir::BasicBlock {
            id: ir::BlockId(0),
            params: Vec::new(),
            instructions: vec![
                ir::Instruction {
                    result: ir::ValueId(0),
                    kind: ir::InstructionKind::ConstI64(20),
                },
                ir::Instruction {
                    result: ir::ValueId(1),
                    kind: ir::InstructionKind::ConstI64(22),
                },
                ir::Instruction {
                    result: ir::ValueId(2),
                    kind: ir::InstructionKind::AddChecked {
                        lhs: ir::ValueId(0),
                        rhs: ir::ValueId(1),
                    },
                },
            ],
            terminator: Some(ir::Terminator::Return {
                value: Some(ir::ValueId(2)),
            }),
        }],
    }
}

fn emit_object_for(source: &ir::Function) -> Result<Vec<u8>, Box<dyn Error>> {
    let isa_builder = isa::lookup_by_name(TARGET_TRIPLE)?;
    let isa = isa_builder.finish(settings::Flags::new(settings::builder()))?;
    let builder = ObjectBuilder::new(isa, "thangix_backend_spike", default_libcall_names())?;
    let mut module = ObjectModule::new(builder);

    lowering::define_function(&mut module, source, FUNCTION_NAME)?;
    Ok(module.finish().emit()?)
}

fn emit_object() -> Result<Vec<u8>, Box<dyn Error>> {
    emit_object_for(&sample_ir())
}

fn validate_x86_64_elf(bytes: &[u8]) -> Result<(), Box<dyn Error>> {
    if bytes.len() < 64 || &bytes[0..4] != b"\x7fELF" {
        return Err("emitted artifact has no valid ELF64 header".into());
    }
    if bytes[4] != 2 || bytes[5] != 1 {
        return Err("emitted artifact is not 64-bit little-endian ELF".into());
    }
    if u16::from_le_bytes([bytes[16], bytes[17]]) != 1 {
        return Err("emitted artifact is not a relocatable object".into());
    }
    if u16::from_le_bytes([bytes[18], bytes[19]]) != 62 {
        return Err("emitted artifact is not x86-64".into());
    }
    Ok(())
}

fn main() -> Result<(), Box<dyn Error>> {
    let output = std::env::args_os()
        .nth(1)
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("thangix-backend-spike.o"));
    let bytes = emit_object()?;
    validate_x86_64_elf(&bytes)?;
    fs::write(&output, &bytes)?;
    println!(
        "validated target={TARGET_TRIPLE} format=ELF64 kind=relocatable machine=x86_64 bytes={} output={}",
        bytes.len(),
        output.display()
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn emits_x86_64_elf_from_verified_checked_ir() {
        let bytes = emit_object().expect("verified IR lowers and emits an object");
        validate_x86_64_elf(&bytes).expect("object header matches requested target");
        assert!(bytes.len() > 64);
    }

    #[test]
    fn emits_object_for_overflowing_ir_without_executing_it() {
        let mut source = sample_ir();
        source.blocks[0].instructions[0].kind = ir::InstructionKind::ConstI64(i64::MAX);
        source.blocks[0].instructions[1].kind = ir::InstructionKind::ConstI64(1);
        let bytes = emit_object_for(&source).expect("overflow path lowers to a status return");
        validate_x86_64_elf(&bytes).expect("object header matches requested target");
    }


    #[test]
    fn emits_object_for_cfg_with_loop_backedge_and_block_arguments() {
        let source = ir::Function {
            entry: ir::BlockId(0),
            result_type: ir::ValueType::I64,
            // Deliberately place the entry block after another block to ensure
            // lowering follows the declared entry ID rather than vector order.
            blocks: vec![
                ir::BasicBlock {
                    id: ir::BlockId(2),
                    params: vec![ir::BlockParam {
                        value: ir::ValueId(6),
                        ty: ir::ValueType::I64,
                    }],
                    instructions: Vec::new(),
                    terminator: Some(ir::Terminator::Return {
                        value: Some(ir::ValueId(6)),
                    }),
                },
                ir::BasicBlock {
                    id: ir::BlockId(0),
                    params: Vec::new(),
                    instructions: vec![ir::Instruction {
                        result: ir::ValueId(0),
                        kind: ir::InstructionKind::ConstI64(0),
                    }],
                    terminator: Some(ir::Terminator::Jump {
                        target: ir::BlockId(1),
                        args: vec![ir::ValueId(0)],
                    }),
                },
                ir::BasicBlock {
                    id: ir::BlockId(1),
                    params: vec![ir::BlockParam {
                        value: ir::ValueId(1),
                        ty: ir::ValueType::I64,
                    }],
                    instructions: vec![
                        ir::Instruction {
                            result: ir::ValueId(2),
                            kind: ir::InstructionKind::ConstI64(1),
                        },
                        ir::Instruction {
                            result: ir::ValueId(3),
                            kind: ir::InstructionKind::AddChecked {
                                lhs: ir::ValueId(1),
                                rhs: ir::ValueId(2),
                            },
                        },
                        ir::Instruction {
                            result: ir::ValueId(4),
                            kind: ir::InstructionKind::ConstI64(4),
                        },
                        ir::Instruction {
                            result: ir::ValueId(5),
                            kind: ir::InstructionKind::CompareI64 {
                                op: ir::IntCompare::Lt,
                                lhs: ir::ValueId(3),
                                rhs: ir::ValueId(4),
                            },
                        },
                    ],
                    terminator: Some(ir::Terminator::BranchBool {
                        condition: ir::ValueId(5),
                        then_target: ir::BlockId(1),
                        then_args: vec![ir::ValueId(3)],
                        else_target: ir::BlockId(2),
                        else_args: vec![ir::ValueId(4)],
                    }),
                },
            ],
        };

        let bytes = emit_object_for(&source)
            .expect("verified CFG with loop and block arguments lowers to an object");
        validate_x86_64_elf(&bytes).expect("object header matches requested target");
    }



    #[test]
    fn emits_object_for_backedge_to_ir_entry_and_unit_return() {
        let source = ir::Function {
            entry: ir::BlockId(0),
            result_type: ir::ValueType::Unit,
            blocks: vec![
                ir::BasicBlock {
                    id: ir::BlockId(1),
                    params: Vec::new(),
                    instructions: Vec::new(),
                    terminator: Some(ir::Terminator::Return { value: None }),
                },
                ir::BasicBlock {
                    id: ir::BlockId(0),
                    params: Vec::new(),
                    instructions: vec![ir::Instruction {
                        result: ir::ValueId(0),
                        kind: ir::InstructionKind::ConstBool(false),
                    }],
                    terminator: Some(ir::Terminator::BranchBool {
                        condition: ir::ValueId(0),
                        then_target: ir::BlockId(0),
                        then_args: Vec::new(),
                        else_target: ir::BlockId(1),
                        else_args: Vec::new(),
                    }),
                },
            ],
        };

        let bytes = emit_object_for(&source)
            .expect("IR-entry backedge and unit return lower to an object");
        validate_x86_64_elf(&bytes).expect("object header matches requested target");
    }

    #[test]
    fn emits_object_for_boolean_block_parameter() {
        let source = ir::Function {
            entry: ir::BlockId(0),
            result_type: ir::ValueType::Bool,
            blocks: vec![
                ir::BasicBlock {
                    id: ir::BlockId(0),
                    params: Vec::new(),
                    instructions: vec![ir::Instruction {
                        result: ir::ValueId(0),
                        kind: ir::InstructionKind::ConstBool(true),
                    }],
                    terminator: Some(ir::Terminator::Jump {
                        target: ir::BlockId(1),
                        args: vec![ir::ValueId(0)],
                    }),
                },
                ir::BasicBlock {
                    id: ir::BlockId(1),
                    params: vec![ir::BlockParam {
                        value: ir::ValueId(1),
                        ty: ir::ValueType::Bool,
                    }],
                    instructions: vec![ir::Instruction {
                        result: ir::ValueId(2),
                        kind: ir::InstructionKind::NotBool {
                            value: ir::ValueId(1),
                        },
                    }],
                    terminator: Some(ir::Terminator::Return {
                        value: Some(ir::ValueId(2)),
                    }),
                },
            ],
        };

        let bytes = emit_object_for(&source)
            .expect("boolean block parameter lowers to an object");
        validate_x86_64_elf(&bytes).expect("object header matches requested target");
    }

    #[test]
    fn emits_object_for_boolean_comparison_ir() {
        let source = ir::Function {
            entry: ir::BlockId(0),
            result_type: ir::ValueType::Bool,
            blocks: vec![ir::BasicBlock {
                id: ir::BlockId(0),
                params: Vec::new(),
                instructions: vec![
                    ir::Instruction {
                        result: ir::ValueId(0),
                        kind: ir::InstructionKind::ConstI64(7),
                    },
                    ir::Instruction {
                        result: ir::ValueId(1),
                        kind: ir::InstructionKind::ConstI64(9),
                    },
                    ir::Instruction {
                        result: ir::ValueId(2),
                        kind: ir::InstructionKind::CompareI64 {
                            op: ir::IntCompare::Lt,
                            lhs: ir::ValueId(0),
                            rhs: ir::ValueId(1),
                        },
                    },
                ],
                terminator: Some(ir::Terminator::Return {
                    value: Some(ir::ValueId(2)),
                }),
            }],
        };
        let bytes = emit_object_for(&source).expect("boolean comparison lowers to an object");
        validate_x86_64_elf(&bytes).expect("object header matches requested target");
    }
}
