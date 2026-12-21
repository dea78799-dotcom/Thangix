use std::error::Error;
use std::fs;
use std::path::PathBuf;

use cranelift_codegen::isa;
use cranelift_codegen::settings;
use cranelift_module::default_libcall_names;
use cranelift_object::{ObjectBuilder, ObjectModule};

#[path = "../../thangix-core/src/ir.rs"]
mod ir;
#[cfg(test)]
#[path = "../../thangix-core/src/vm.rs"]
mod vm;
#[cfg(test)]
#[path = "../../thangix-core/src/bytecode.rs"]
mod bytecode;
#[cfg(test)]
#[path = "../../thangix-core/src/ir_builder.rs"]
mod ir_builder;
mod lowering;

const TARGET_TRIPLE: &str = "x86_64-unknown-linux-gnu";
#[cfg(target_arch = "x86_64")]
const NATIVE_TARGET_TRIPLE: &str = "x86_64-unknown-linux-gnu";
#[cfg(target_arch = "aarch64")]
const NATIVE_TARGET_TRIPLE: &str = "aarch64-unknown-linux-gnu";
#[cfg(target_arch = "x86_64")]
const NATIVE_ELF_MACHINE: u16 = 62;
#[cfg(target_arch = "aarch64")]
const NATIVE_ELF_MACHINE: u16 = 183;
const FUNCTION_NAME: &str = "thangix_spike_answer";

fn sample_ir() -> ir::Function {
    ir::Function {
        params: Vec::new(),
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

fn sample_module() -> ir::Module {
    let signature = ir::FunctionSignature {
        params: vec![ir::ValueType::I64, ir::ValueType::I64],
        result_type: ir::ValueType::I64,
    };
    let caller = ir::Function {
        params: Vec::new(),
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
                    kind: ir::InstructionKind::Call {
                        function: ir::FunctionId(1),
                        args: vec![ir::ValueId(0), ir::ValueId(1)],
                        signature,
                    },
                },
            ],
            terminator: Some(ir::Terminator::Return {
                value: Some(ir::ValueId(2)),
            }),
        }],
    };
    let callee = ir::Function {
        params: vec![ir::ValueType::I64, ir::ValueType::I64],
        entry: ir::BlockId(0),
        result_type: ir::ValueType::I64,
        blocks: vec![ir::BasicBlock {
            id: ir::BlockId(0),
            params: Vec::new(),
            instructions: vec![
                ir::Instruction {
                    result: ir::ValueId(0),
                    kind: ir::InstructionKind::FunctionParam { index: 0 },
                },
                ir::Instruction {
                    result: ir::ValueId(1),
                    kind: ir::InstructionKind::FunctionParam { index: 1 },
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
    };
    ir::Module {
        functions: vec![caller, callee],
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

fn emit_object_for_module(source: &ir::Module) -> Result<Vec<u8>, Box<dyn Error>> {
    emit_object_for_module_target(source, TARGET_TRIPLE)
}

fn emit_object_for_module_target(
    source: &ir::Module,
    target_triple: &str,
) -> Result<Vec<u8>, Box<dyn Error>> {
    let isa_builder = isa::lookup_by_name(target_triple)?;
    let isa = isa_builder.finish(settings::Flags::new(settings::builder()))?;
    let builder = ObjectBuilder::new(isa, "thangix_backend_spike", default_libcall_names())?;
    let mut module = ObjectModule::new(builder);

    lowering::define_module(&mut module, source)?;
    Ok(module.finish().emit()?)
}

fn emit_native_object_for(source: &ir::Function) -> Result<Vec<u8>, Box<dyn Error>> {
    let isa_builder = isa::lookup_by_name(NATIVE_TARGET_TRIPLE)?;
    let isa = isa_builder.finish(settings::Flags::new(settings::builder()))?;
    let builder = ObjectBuilder::new(isa, "thangix_backend_spike", default_libcall_names())?;
    let mut module = ObjectModule::new(builder);

    lowering::define_function(&mut module, source, FUNCTION_NAME)?;
    Ok(module.finish().emit()?)
}

fn emit_native_object_for_module(source: &ir::Module) -> Result<Vec<u8>, Box<dyn Error>> {
    let isa_builder = isa::lookup_by_name(NATIVE_TARGET_TRIPLE)?;
    let isa = isa_builder.finish(settings::Flags::new(settings::builder()))?;
    let builder = ObjectBuilder::new(isa, "thangix_backend_spike", default_libcall_names())?;
    let mut module = ObjectModule::new(builder);

    lowering::define_module(&mut module, source)?;
    Ok(module.finish().emit()?)
}

fn validate_native_elf(bytes: &[u8]) -> Result<(), Box<dyn Error>> {
    validate_elf_machine(bytes, NATIVE_ELF_MACHINE)
}

fn emit_object() -> Result<Vec<u8>, Box<dyn Error>> {
    emit_object_for_module(&sample_module())
}

fn validate_elf_machine(bytes: &[u8], expected_machine: u16) -> Result<(), Box<dyn Error>> {
    if bytes.len() < 64 || &bytes[0..4] != b"\x7fELF" {
        return Err("emitted artifact has no valid ELF64 header".into());
    }
    if bytes[4] != 2 || bytes[5] != 1 {
        return Err("emitted artifact is not 64-bit little-endian ELF".into());
    }
    if u16::from_le_bytes([bytes[16], bytes[17]]) != 1 {
        return Err("emitted artifact is not a relocatable object".into());
    }
    let actual_machine = u16::from_le_bytes([bytes[18], bytes[19]]);
    if actual_machine != expected_machine {
        return Err(format!(
            "emitted artifact machine mismatch: expected {expected_machine}, got {actual_machine}"
        ).into());
    }
    Ok(())
}

fn validate_x86_64_elf(bytes: &[u8]) -> Result<(), Box<dyn Error>> {
    validate_elf_machine(bytes, 62)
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
    fn emits_x86_64_elf_from_verified_direct_call_module() {
        let bytes = emit_object().expect("verified IR lowers and emits an object");
        validate_x86_64_elf(&bytes).expect("object header matches requested target");
        assert!(bytes.len() > 64);
    }

    #[cfg(target_arch = "aarch64")]
    #[test]
    fn emits_aarch64_elf_from_verified_direct_call_module() {
        let bytes = emit_object_for_module_target(
            &sample_module(),
            "aarch64-unknown-linux-gnu",
        )
        .expect("verified direct-call IR lowers for AArch64");
        validate_elf_machine(&bytes, 183).expect("object header identifies AArch64");
        assert!(bytes.len() > 64);
    }

    #[test]
    fn rejects_invalid_ir_before_object_emission() {
        let mut undefined_return = sample_ir();
        undefined_return.blocks[0].terminator = Some(ir::Terminator::Return {
            value: Some(ir::ValueId(99)),
        });
        assert!(matches!(
            undefined_return.verify(),
            Err(ir::VerifyError::UndefinedValue(ir::ValueId(99)))
        ));
        assert!(emit_object_for(&undefined_return).is_err());

        let mut mismatched_return = sample_ir();
        mismatched_return.result_type = ir::ValueType::Bool;
        assert!(matches!(
            mismatched_return.verify(),
            Err(ir::VerifyError::TypeMismatch {
                value: ir::ValueId(2),
                expected: ir::ValueType::Bool,
                actual: ir::ValueType::I64,
            })
        ));
        assert!(emit_object_for(&mismatched_return).is_err());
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
            params: Vec::new(),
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
            params: Vec::new(),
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
            params: Vec::new(),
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
            params: Vec::new(),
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

    #[cfg(any(target_arch = "x86_64", target_arch = "aarch64"))]
    mod vm_parity {
        use super::*;
        use std::process::Command;
        use std::sync::atomic::{AtomicU64, Ordering};

        static NEXT_TEMP_ID: AtomicU64 = AtomicU64::new(0);

        struct TestDirectory(PathBuf);

        impl TestDirectory {
            fn new() -> Self {
                let id = NEXT_TEMP_ID.fetch_add(1, Ordering::Relaxed);
                let path = std::env::temp_dir().join(format!(
                    "thangix-native-parity-{}-{id}",
                    std::process::id()
                ));
                fs::create_dir(&path).expect("create isolated parity test directory");
                Self(path)
            }
        }

        impl Drop for TestDirectory {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }

        fn encode_thxb_with_locals(code: &[vm::Instruction], local_count: usize) -> Vec<u8> {
            let mut bytes = Vec::with_capacity(
                bytecode::HEADER_SIZE + code.len() * bytecode::INSTRUCTION_SIZE,
            );
            bytes.extend_from_slice(bytecode::MAGIC);
            bytes.extend_from_slice(&bytecode::FORMAT_MAJOR.to_le_bytes());
            bytes.extend_from_slice(&bytecode::FORMAT_MINOR.to_le_bytes());
            bytes.extend_from_slice(&(code.len() as u32).to_le_bytes());
            bytes.extend_from_slice(&(local_count as u32).to_le_bytes());
            for instruction in code {
                bytes.push(instruction.opcode as u8);
                bytes.extend_from_slice(&instruction.operand.to_le_bytes());
            }
            bytes
        }

        fn encode_thxb(code: &[vm::Instruction]) -> Vec<u8> {
            encode_thxb_with_locals(code, 0)
        }

        fn run_native_with_optimization_and_null_output(
            source: &ir::Function,
            optimization: &str,
            null_output: bool,
        ) -> (i32, i64) {
            const GUARD_BEFORE: u64 = 0x1122_3344_5566_7788;
            const GUARD_AFTER: u64 = 0x8877_6655_4433_2211;

            let directory = TestDirectory::new();
            let object_path = directory.0.join("generated.o");
            let runner_path = directory.0.join("runner.c");
            let executable_path = directory.0.join("runner");

            let object = emit_native_object_for(source).expect("lower verified IR to native ELF");
            validate_native_elf(&object).expect("validate generated object before execution");
            fs::write(&object_path, object).expect("write generated object");

            let runner_source = concat!(
                    "#include <stddef.h>\n",
                    "#include <stdint.h>\n",
                    "#include <stdio.h>\n",
                    "#include <unistd.h>\n",
                    "struct guarded_output { uint64_t before; int64_t value; uint64_t after; };\n",
                    "_Static_assert(offsetof(struct guarded_output, value) == 8, \"output offset\");\n",
                    "_Static_assert(offsetof(struct guarded_output, after) == 16, \"after guard offset\");\n",
                    "extern int32_t thangix_spike_answer(int64_t *output);\n",
                    "typedef int32_t (*thangix_entry_fn)(int64_t *);\n",
                    "_Static_assert(sizeof(int32_t) == 4, \"status width\");\n",
                    "_Static_assert(sizeof(int64_t) == 8, \"value width\");\n",
                    "_Static_assert(_Alignof(int64_t) == 8, \"value alignment\");\n",
                    "_Static_assert(offsetof(struct guarded_output, value) % _Alignof(int64_t) == 0, \"output alignment\");\n",
                    "_Static_assert(_Generic(&thangix_spike_answer, thangix_entry_fn: 1, default: 0), \"C ABI function type\");\n",
                    "int main(void) {\n",
                    "    alarm(2);\n",
                    "    struct guarded_output output = { UINT64_C(0x1122334455667788), -INT64_C(1234567890123456789), UINT64_C(0x8877665544332211) };\n",
                    "    thangix_entry_fn entry = &thangix_spike_answer;\n",
                    "    int32_t status = THANGIX_ENTRY_CALL;\n",
                    "    printf(\"%d %lld %llu %llu\\n\", status, (long long)output.value, (unsigned long long)output.before, (unsigned long long)output.after);\n",
                    "    return 0;\n",
                    "}\n",
            )
            .replace(
                "THANGIX_ENTRY_CALL",
                if null_output { "entry(NULL)" } else { "entry(&output.value)" },
            );
            fs::write(&runner_path, runner_source)
                .expect("write native parity runner");

            let compile = Command::new("cc")
                .arg("-std=c11")
                .arg("-Wall")
                .arg("-Wextra")
                .arg("-Werror")
                .arg(optimization)
                .arg(&object_path)
                .arg(&runner_path)
                .arg("-o")
                .arg(&executable_path)
                .output()
                .expect("invoke system C linker for native parity test");
            assert!(
                compile.status.success(),
                "native parity link failed: {}",
                String::from_utf8_lossy(&compile.stderr)
            );

            let execution = Command::new(&executable_path)
                .output()
                .expect("execute generated x86-64 test function");
            assert!(
                execution.status.success(),
                "native parity runner failed: {}",
                String::from_utf8_lossy(&execution.stderr)
            );
            let output = String::from_utf8(execution.stdout)
                .expect("native runner output is UTF-8");
            let mut fields = output.split_whitespace();
            let status = fields
                .next()
                .expect("native runner emits status")
                .parse::<i32>()
                .expect("native status is an integer");
            let value = fields
                .next()
                .expect("native runner emits result")
                .parse::<i64>()
                .expect("native result is an integer");
            let guard_before = fields
                .next()
                .expect("native runner emits leading guard")
                .parse::<u64>()
                .expect("leading guard is an unsigned integer");
            let guard_after = fields
                .next()
                .expect("native runner emits trailing guard")
                .parse::<u64>()
                .expect("trailing guard is an unsigned integer");
            assert!(fields.next().is_none(), "native runner emits exactly four fields");
            if !null_output {
                assert_eq!(guard_before, GUARD_BEFORE, "native output pointer overwrote the leading guard");
                assert_eq!(guard_after, GUARD_AFTER, "native output pointer overwrote the trailing guard");
            }
            (status, value)
        }

        fn run_native_with_optimization(
            source: &ir::Function,
            optimization: &str,
        ) -> (i32, i64) {
            run_native_with_optimization_and_null_output(source, optimization, false)
        }

        fn run_native(source: &ir::Function) -> (i32, i64) {
            run_native_with_optimization(source, "-O0")
        }

        fn run_native_module(module: &ir::Module, optimization: &str) -> (i32, i64) {
            const SENTINEL: i64 = -1_234_567_890_123_456_789;
            let directory = TestDirectory::new();
            let object_path = directory.0.join("generated.o");
            let runner_path = directory.0.join("runner.c");
            let executable_path = directory.0.join("runner");
            let object = emit_native_object_for_module(module).expect("lower verified module");
            validate_native_elf(&object).expect("validate module object");
            fs::write(&object_path, object).expect("write module object");
            let runner = concat!(
                "#include <stdint.h>\n",
                "#include <stdio.h>\n",
                "#include <unistd.h>\n",
                "extern int32_t thangix_spike_answer(int64_t *);\n",
                "int main(void) {\n",
                "  alarm(2);\n",
                "  int64_t output = INT64_C(-1234567890123456789);\n",
                "  int32_t status = thangix_spike_answer(&output);\n",
                "  printf(\"%d %lld\\n\", status, (long long)output);\n",
                "  return 0;\n",
                "}\n"
            );
            fs::write(&runner_path, runner).expect("write module runner");
            let compile = Command::new("cc")
                .arg("-std=c11")
                .arg("-Wall")
                .arg("-Wextra")
                .arg("-Werror")
                .arg(optimization)
                .arg(&object_path)
                .arg(&runner_path)
                .arg("-o")
                .arg(&executable_path)
                .output()
                .expect("link native module runner");
            assert!(
                compile.status.success(),
                "module link failed: {}",
                String::from_utf8_lossy(&compile.stderr)
            );
            let execution = Command::new(&executable_path)
                .output()
                .expect("execute native module runner");
            assert!(
                execution.status.success(),
                "module runner failed: {}",
                String::from_utf8_lossy(&execution.stderr)
            );
            let output = String::from_utf8(execution.stdout).expect("module output is UTF-8");
            let mut fields = output.split_whitespace();
            let status = fields.next().expect("status").parse().expect("integer status");
            let value = fields.next().expect("value").parse().expect("integer value");
            assert!(fields.next().is_none(), "module runner emits exactly two fields");
            if status != 0 {
                assert_eq!(value, SENTINEL, "failed calls must not overwrite caller output");
            }
            (status, value)
        }

        fn direct_call_module(lhs: i64, rhs: i64) -> ir::Module {
            let signature = ir::FunctionSignature {
                params: vec![ir::ValueType::I64, ir::ValueType::I64],
                result_type: ir::ValueType::I64,
            };
            let caller = ir::Function {
                params: Vec::new(),
                entry: ir::BlockId(0),
                result_type: ir::ValueType::I64,
                blocks: vec![ir::BasicBlock {
                    id: ir::BlockId(0),
                    params: Vec::new(),
                    instructions: vec![
                        ir::Instruction { result: ir::ValueId(0), kind: ir::InstructionKind::ConstI64(lhs) },
                        ir::Instruction { result: ir::ValueId(1), kind: ir::InstructionKind::ConstI64(rhs) },
                        ir::Instruction {
                            result: ir::ValueId(2),
                            kind: ir::InstructionKind::Call {
                                function: ir::FunctionId(1),
                                args: vec![ir::ValueId(0), ir::ValueId(1)],
                                signature,
                            },
                        },
                    ],
                    terminator: Some(ir::Terminator::Return { value: Some(ir::ValueId(2)) }),
                }],
            };
            let callee = ir::Function {
                params: vec![ir::ValueType::I64, ir::ValueType::I64],
                entry: ir::BlockId(0),
                result_type: ir::ValueType::I64,
                blocks: vec![ir::BasicBlock {
                    id: ir::BlockId(0),
                    params: Vec::new(),
                    instructions: vec![
                        ir::Instruction { result: ir::ValueId(0), kind: ir::InstructionKind::FunctionParam { index: 0 } },
                        ir::Instruction { result: ir::ValueId(1), kind: ir::InstructionKind::FunctionParam { index: 1 } },
                        ir::Instruction {
                            result: ir::ValueId(2),
                            kind: ir::InstructionKind::AddChecked { lhs: ir::ValueId(0), rhs: ir::ValueId(1) },
                        },
                    ],
                    terminator: Some(ir::Terminator::Return { value: Some(ir::ValueId(2)) }),
                }],
            };
            ir::Module { functions: vec![caller, callee] }
        }

        fn bool_direct_call_module() -> ir::Module {
            let signature = ir::FunctionSignature {
                params: vec![ir::ValueType::Bool],
                result_type: ir::ValueType::Bool,
            };
            let caller = ir::Function {
                params: Vec::new(),
                entry: ir::BlockId(0),
                result_type: ir::ValueType::Bool,
                blocks: vec![ir::BasicBlock {
                    id: ir::BlockId(0),
                    params: Vec::new(),
                    instructions: vec![
                        ir::Instruction { result: ir::ValueId(0), kind: ir::InstructionKind::ConstBool(true) },
                        ir::Instruction {
                            result: ir::ValueId(1),
                            kind: ir::InstructionKind::Call {
                                function: ir::FunctionId(1),
                                args: vec![ir::ValueId(0)],
                                signature,
                            },
                        },
                    ],
                    terminator: Some(ir::Terminator::Return { value: Some(ir::ValueId(1)) }),
                }],
            };
            let callee = ir::Function {
                params: vec![ir::ValueType::Bool],
                entry: ir::BlockId(0),
                result_type: ir::ValueType::Bool,
                blocks: vec![ir::BasicBlock {
                    id: ir::BlockId(0),
                    params: Vec::new(),
                    instructions: vec![ir::Instruction {
                        result: ir::ValueId(0),
                        kind: ir::InstructionKind::FunctionParam { index: 0 },
                    }],
                    terminator: Some(ir::Terminator::Return { value: Some(ir::ValueId(0)) }),
                }],
            };
            ir::Module { functions: vec![caller, callee] }
        }

        fn unit_direct_call_module() -> ir::Module {
            let signature = ir::FunctionSignature {
                params: Vec::new(),
                result_type: ir::ValueType::Unit,
            };
            let caller = ir::Function {
                params: Vec::new(),
                entry: ir::BlockId(0),
                result_type: ir::ValueType::I64,
                blocks: vec![ir::BasicBlock {
                    id: ir::BlockId(0),
                    params: Vec::new(),
                    instructions: vec![
                        ir::Instruction {
                            result: ir::ValueId(0),
                            kind: ir::InstructionKind::Call {
                                function: ir::FunctionId(1),
                                args: Vec::new(),
                                signature,
                            },
                        },
                        ir::Instruction { result: ir::ValueId(1), kind: ir::InstructionKind::ConstI64(40) },
                        ir::Instruction { result: ir::ValueId(2), kind: ir::InstructionKind::ConstI64(2) },
                        ir::Instruction {
                            result: ir::ValueId(3),
                            kind: ir::InstructionKind::AddChecked { lhs: ir::ValueId(1), rhs: ir::ValueId(2) },
                        },
                    ],
                    terminator: Some(ir::Terminator::Return { value: Some(ir::ValueId(3)) }),
                }],
            };
            let callee = ir::Function {
                params: Vec::new(),
                entry: ir::BlockId(0),
                result_type: ir::ValueType::Unit,
                blocks: vec![ir::BasicBlock {
                    id: ir::BlockId(0),
                    params: Vec::new(),
                    instructions: Vec::new(),
                    terminator: Some(ir::Terminator::Return { value: None }),
                }],
            };
            ir::Module { functions: vec![caller, callee] }
        }

        #[derive(Clone, Copy)]
        enum NativeArgument {
            I64(i64),
            Bool(bool),
        }

        fn run_native_with_arguments(
            source: &ir::Function,
            arguments: &[NativeArgument],
            optimization: &str,
        ) -> (i32, i64) {
            const GUARD_BEFORE: u64 = 0x1122_3344_5566_7788;
            const GUARD_AFTER: u64 = 0x8877_6655_4433_2211;
            assert_eq!(source.params.len(), arguments.len());
            let mut c_types = Vec::with_capacity(arguments.len());
            let mut c_values = Vec::with_capacity(arguments.len());
            for (ty, argument) in source.params.iter().zip(arguments) {
                match (ty, argument) {
                    (ir::ValueType::I64, NativeArgument::I64(value)) => {
                        c_types.push("int64_t");
                        c_values.push(format!("INT64_C({value})"));
                    }
                    (ir::ValueType::Bool, NativeArgument::Bool(value)) => {
                        c_types.push("bool");
                        c_values.push(if *value { "true" } else { "false" }.to_owned());
                    }
                    _ => panic!("native argument type does not match Verified IR signature"),
                }
            }
            let declarations = c_types
                .iter()
                .enumerate()
                .map(|(index, ty)| format!("{ty} arg{index}"))
                .collect::<Vec<_>>()
                .join(", ");
            let pointer_types = c_types.join(", ");
            let call_values = c_values.join(", ");
            let declarations = format!(", {declarations}");
            let pointer_types = format!(", {pointer_types}");
            let call_values = format!(", {call_values}");

            let directory = TestDirectory::new();
            let object_path = directory.0.join("generated.o");
            let runner_path = directory.0.join("runner.c");
            let executable_path = directory.0.join("runner");
            let object = emit_native_object_for(source).expect("lower parameterized IR to native ELF");
            validate_native_elf(&object).expect("validate generated object before execution");
            fs::write(&object_path, object).expect("write generated object");

            let runner_source = format!(
                "#include <stdbool.h>\n#include <stddef.h>\n#include <stdint.h>\n#include <stdio.h>\n#include <unistd.h>\n                 struct guarded_output {{ uint64_t before; int64_t value; uint64_t after; }};\n                 extern int32_t thangix_spike_answer(int64_t *output{declarations});\n                 typedef int32_t (*thangix_entry_fn)(int64_t *{pointer_types});\n                 _Static_assert(sizeof(int32_t) == 4, \"status width\");\n                 _Static_assert(sizeof(int64_t) == 8, \"value width\");\n                 _Static_assert(offsetof(struct guarded_output, value) == 8, \"output offset\");\n                 _Static_assert(offsetof(struct guarded_output, after) == 16, \"trailing guard offset\");\n                 _Static_assert(_Generic(&thangix_spike_answer, thangix_entry_fn: 1, default: 0), \"C ABI function type\");\n                 int main(void) {{\n                 alarm(2);\n                 struct guarded_output output = {{ UINT64_C(0x1122334455667788), -INT64_C(1234567890123456789), UINT64_C(0x8877665544332211) }};\n                 thangix_entry_fn entry = &thangix_spike_answer;\n                 int32_t status = entry(&output.value{call_values});\n                 printf(\"%d %lld %llu %llu\\n\", status, (long long)output.value, (unsigned long long)output.before, (unsigned long long)output.after);\n                 return 0;\n                 }}\n"
            );
            fs::write(&runner_path, runner_source).expect("write parameterized C ABI runner");

            let compile = Command::new("cc")
                .arg("-std=c11")
                .arg("-Wall")
                .arg("-Wextra")
                .arg("-Werror")
                .arg(optimization)
                .arg(&object_path)
                .arg(&runner_path)
                .arg("-o")
                .arg(&executable_path)
                .output()
                .expect("invoke C linker for parameterized native parity test");
            assert!(
                compile.status.success(),
                "parameterized native link failed: {}",
                String::from_utf8_lossy(&compile.stderr)
            );
            let execution = Command::new(&executable_path)
                .output()
                .expect("execute generated parameterized x86-64 function");
            assert!(
                execution.status.success(),
                "parameterized native runner failed: {}",
                String::from_utf8_lossy(&execution.stderr)
            );
            let output = String::from_utf8(execution.stdout).expect("native output is UTF-8");
            let mut fields = output.split_whitespace();
            let status = fields.next().expect("native status").parse::<i32>().expect("integer status");
            let value = fields.next().expect("native result").parse::<i64>().expect("integer result");
            let before = fields.next().expect("leading guard").parse::<u64>().expect("integer guard");
            let after = fields.next().expect("trailing guard").parse::<u64>().expect("integer guard");
            assert!(fields.next().is_none(), "native runner emits exactly four fields");
            assert_eq!(before, GUARD_BEFORE, "native function overwrote leading guard");
            assert_eq!(after, GUARD_AFTER, "native function overwrote trailing guard");
            (status, value)
        }

        fn assert_parameterized_program_parity(
            name: &str,
            code: &[vm::Instruction],
            param_types: &[ir::ValueType],
            arguments: &[NativeArgument],
        ) {
            assert_eq!(param_types.len(), arguments.len());
            let bytes = encode_thxb_with_locals(code, arguments.len());
            let decoded = bytecode::decode_program(&bytes)
                .unwrap_or_else(|error| panic!("{name}: decode THXB: {error:?}"));
            let vm_arguments = arguments
                .iter()
                .map(|argument| match argument {
                    NativeArgument::I64(value) => vm::Value::Int(*value),
                    NativeArgument::Bool(value) => vm::Value::Bool(*value),
                })
                .collect::<Vec<_>>();
            let vm_result = vm::execute_with_args(
                &decoded.instructions,
                decoded.local_count,
                &vm_arguments,
                vm::DEFAULT_MAX_STEPS,
            );
            let source = ir_builder::build_ir_with_params(&decoded, param_types)
                .unwrap_or_else(|error| panic!("{name}: build parameterized IR: {error:?}"));
            for optimization in ["-O0", "-O2"] {
                let (native_status, native_value) =
                    run_native_with_arguments(&source, arguments, optimization);
                match &vm_result {
                    Ok(result) => {
                        assert_eq!(native_status, 0, "{name}: status at {optimization}");
                        let expected = match result.value {
                            Some(vm::Value::Int(value)) => value,
                            Some(vm::Value::Bool(value)) => if value { 1 } else { 0 },
                            None => -1_234_567_890_123_456_789,
                        };
                        assert_eq!(native_value, expected, "{name}: result at {optimization}");
                    }
                    Err(vm::VmError::ArithmeticOverflow) => {
                        assert_eq!(native_status, 13, "{name}: overflow status at {optimization}");
                        assert_eq!(
                            native_value,
                            -1_234_567_890_123_456_789,
                            "{name}: overflow must preserve output at {optimization}"
                        );
                    }
                    other => panic!("{name}: unexpected VM result: {other:?}"),
                }
            }
        }

        fn format_thxb_hex(bytes: &[u8]) -> String {
            bytes.iter().map(|byte| format!("{byte:02x}")).collect::<Vec<_>>().join("")
        }

        fn assert_program_parity(name: &str, code: &[vm::Instruction]) {
            let bytes = encode_thxb(code);
            let case = format!("{name}; THXB={}", format_thxb_hex(&bytes));
            eprintln!("native parity case: {case}");
            let decoded = bytecode::decode_program(&bytes)
                .unwrap_or_else(|error| panic!("{case}: decode THXB: {error:?}"));
            let vm_result = vm::execute(
                &decoded.instructions,
                decoded.local_count,
                vm::DEFAULT_MAX_STEPS,
            );
            let source = ir_builder::build_ir(&decoded)
                .unwrap_or_else(|error| panic!("{case}: build verified IR: {error:?}"));
            let (native_status, native_value) = run_native(&source);

            match vm_result {
                Ok(result) => {
                    assert_eq!(native_status, 0, "{case}: native status");
                    let expected = match result.value {
                        Some(vm::Value::Int(value)) => value,
                        Some(vm::Value::Bool(value)) => if value { 1 } else { 0 },
                        None => -1_234_567_890_123_456_789,
                    };
                    assert_eq!(native_value, expected, "{case}: native result / ABI output slot");
                }
                Err(vm::VmError::ArithmeticOverflow) => {
                    assert_eq!(native_status, 13, "{case}: overflow status");
                    assert_eq!(
                        native_value,
                        -1_234_567_890_123_456_789,
                        "{case}: overflow must not publish a partial result"
                    );
                }
                other => panic!("{case}: unexpected VM result: {other:?}"),
            }
        }

        fn instruction(opcode: vm::Opcode, operand: i64) -> vm::Instruction {
            vm::Instruction::new(opcode, operand)
        }

        fn next_seed(seed: &mut u64) -> u64 {
            *seed = seed
                .wrapping_mul(6_364_136_223_846_793_005)
                .wrapping_add(1_442_695_040_888_963_407);
            *seed
        }

        fn push_generated_int_expression(
            code: &mut Vec<vm::Instruction>,
            seed: &mut u64,
            depth: usize,
        ) {
            let choice = next_seed(seed);
            if depth == 0 || choice % 4 == 0 {
                const VALUES: [i64; 10] = [
                    i64::MIN,
                    i64::MAX,
                    -17,
                    -3,
                    -1,
                    0,
                    1,
                    2,
                    7,
                    19,
                ];
                let index = ((choice >> 32) as usize) % VALUES.len();
                code.push(instruction(vm::Opcode::ConstInt, VALUES[index]));
                return;
            }

            push_generated_int_expression(code, seed, depth - 1);
            push_generated_int_expression(code, seed, depth - 1);
            let opcode = match next_seed(seed) % 3 {
                0 => vm::Opcode::Add,
                1 => vm::Opcode::Sub,
                _ => vm::Opcode::Mul,
            };
            code.push(instruction(opcode, 0));
        }

        fn push_generated_bool_expression(
            code: &mut Vec<vm::Instruction>,
            seed: &mut u64,
            depth: usize,
        ) {
            push_generated_int_expression(code, seed, depth);
            push_generated_int_expression(code, seed, depth);
            let opcode = match next_seed(seed) % 4 {
                0 => vm::Opcode::Equal,
                1 => vm::Opcode::Less,
                2 => vm::Opcode::LessEqual,
                _ => vm::Opcode::GreaterEqual,
            };
            code.push(instruction(opcode, 0));
            if next_seed(seed) & 1 == 1 {
                code.push(instruction(vm::Opcode::Not, 0));
            }
        }

        #[test]
        fn c_abi_signature_and_output_contract_hold_under_optimization() {
            const SENTINEL: i64 = -1_234_567_890_123_456_789;
            let cases: [(&str, Vec<vm::Instruction>, i32, i64); 4] = [
                (
                    "signed i64 result",
                    vec![
                        instruction(vm::Opcode::ConstInt, i64::MIN),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                    0,
                    i64::MIN,
                ),
                (
                    "boolean result widened to i64",
                    vec![
                        instruction(vm::Opcode::ConstBool, 1),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                    0,
                    1,
                ),
                (
                    "unit result leaves output unchanged",
                    vec![instruction(vm::Opcode::Halt, 0)],
                    0,
                    SENTINEL,
                ),
                (
                    "overflow status leaves output unchanged",
                    vec![
                        instruction(vm::Opcode::ConstInt, i64::MAX),
                        instruction(vm::Opcode::ConstInt, 1),
                        instruction(vm::Opcode::Add, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                    13,
                    SENTINEL,
                ),
            ];

            for (name, code, expected_status, expected_value) in cases {
                let bytes = encode_thxb(&code);
                let decoded = bytecode::decode_program(&bytes)
                    .unwrap_or_else(|error| panic!("{name}: decode THXB: {error:?}"));
                let source = ir_builder::build_ir(&decoded)
                    .unwrap_or_else(|error| panic!("{name}: build verified IR: {error:?}"));
                let (status, value) = run_native_with_optimization(&source, "-O2");
                assert_eq!(status, expected_status, "{name}: C ABI status");
                assert_eq!(value, expected_value, "{name}: C ABI output slot");
            }
        }

        #[test]
        fn typed_i64_arguments_match_vm_at_o0_and_o2() {
            let code = [
                instruction(vm::Opcode::LoadLocal, 0),
                instruction(vm::Opcode::LoadLocal, 1),
                instruction(vm::Opcode::Add, 0),
                instruction(vm::Opcode::Halt, 0),
            ];
            for (lhs, rhs) in [(19_i64, 23_i64), (-17, 4), (i64::MAX, 1)] {
                assert_parameterized_program_parity(
                    &format!("i64 arguments {lhs} + {rhs}"),
                    &code,
                    &[ir::ValueType::I64, ir::ValueType::I64],
                    &[NativeArgument::I64(lhs), NativeArgument::I64(rhs)],
                );
            }
        }

        #[test]
        fn typed_bool_argument_and_cfg_forwarding_match_vm() {
            let not_code = [
                instruction(vm::Opcode::LoadLocal, 0),
                instruction(vm::Opcode::Not, 0),
                instruction(vm::Opcode::Halt, 0),
            ];
            for value in [false, true] {
                assert_parameterized_program_parity(
                    &format!("bool argument not {value}"),
                    &not_code,
                    &[ir::ValueType::Bool],
                    &[NativeArgument::Bool(value)],
                );
            }

            let branch_code = [
                instruction(vm::Opcode::LoadLocal, 0),
                instruction(vm::Opcode::JumpIfFalse, 4),
                instruction(vm::Opcode::ConstInt, 11),
                instruction(vm::Opcode::Jump, 5),
                instruction(vm::Opcode::ConstInt, 22),
                instruction(vm::Opcode::Halt, 0),
            ];
            for value in [false, true] {
                assert_parameterized_program_parity(
                    &format!("bool argument through CFG {value}"),
                    &branch_code,
                    &[ir::ValueType::Bool],
                    &[NativeArgument::Bool(value)],
                );
            }
        }

        #[test]
        fn mixed_bool_and_i64_arguments_preserve_abi_order() {
            let code = [
                instruction(vm::Opcode::LoadLocal, 0),
                instruction(vm::Opcode::JumpIfFalse, 6),
                instruction(vm::Opcode::LoadLocal, 1),
                instruction(vm::Opcode::ConstInt, 10),
                instruction(vm::Opcode::Add, 0),
                instruction(vm::Opcode::Jump, 9),
                instruction(vm::Opcode::LoadLocal, 1),
                instruction(vm::Opcode::ConstInt, 10),
                instruction(vm::Opcode::Sub, 0),
                instruction(vm::Opcode::Halt, 0),
            ];
            for enabled in [false, true] {
                assert_parameterized_program_parity(
                    &format!("mixed bool/i64 ABI arguments enabled={enabled}"),
                    &code,
                    &[ir::ValueType::Bool, ir::ValueType::I64],
                    &[NativeArgument::Bool(enabled), NativeArgument::I64(32)],
                );
            }
        }

        #[test]
        fn null_output_pointer_returns_invalid_argument_without_crashing() {
            let code = [
                instruction(vm::Opcode::ConstInt, 77),
                instruction(vm::Opcode::Halt, 0),
            ];
            let bytes = encode_thxb(&code);
            let decoded = bytecode::decode_program(&bytes).expect("decode null-pointer case");
            let source = ir_builder::build_ir(&decoded).expect("build null-pointer case IR");

            for optimization in ["-O0", "-O2"] {
                // The guarded_output sentinel is not passed to the callee in
                // this case, so only the returned status proves null rejection.
                let (status, _unrelated_output_value) =
                    run_native_with_optimization_and_null_output(&source, optimization, true);
                assert_eq!(status, 14, "null output pointer status at {optimization}");
            }
        }

        #[test]
        fn generated_x86_64_code_matches_vm_for_supported_thxb_programs() {
            let cases: Vec<(&str, Vec<vm::Instruction>)> = vec![
                (
                    "checked addition",
                    vec![
                        instruction(vm::Opcode::ConstInt, 19),
                        instruction(vm::Opcode::ConstInt, 23),
                        instruction(vm::Opcode::Add, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                ),
                (
                    "checked subtraction and multiplication",
                    vec![
                        instruction(vm::Opcode::ConstInt, 9),
                        instruction(vm::Opcode::ConstInt, 3),
                        instruction(vm::Opcode::Sub, 0),
                        instruction(vm::Opcode::ConstInt, 4),
                        instruction(vm::Opcode::Mul, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                ),
                (
                    "integer comparison",
                    vec![
                        instruction(vm::Opcode::ConstInt, 7),
                        instruction(vm::Opcode::ConstInt, 9),
                        instruction(vm::Opcode::Less, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                ),
                (
                    "boolean equality",
                    vec![
                        instruction(vm::Opcode::ConstBool, 1),
                        instruction(vm::Opcode::ConstBool, 0),
                        instruction(vm::Opcode::Equal, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                ),
                (
                    "conditional branch and block arguments",
                    vec![
                        instruction(vm::Opcode::ConstBool, 0),
                        instruction(vm::Opcode::JumpIfFalse, 4),
                        instruction(vm::Opcode::ConstBool, 1),
                        instruction(vm::Opcode::Jump, 5),
                        instruction(vm::Opcode::ConstBool, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                ),
                (
                    "loop backedge and block parameters",
                    vec![
                        instruction(vm::Opcode::ConstInt, 42),
                        instruction(vm::Opcode::ConstBool, 1),
                        instruction(vm::Opcode::Jump, 3),
                        instruction(vm::Opcode::JumpIfFalse, 6),
                        instruction(vm::Opcode::ConstBool, 0),
                        instruction(vm::Opcode::Jump, 3),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                ),
                (
                    "checked addition overflow",
                    vec![
                        instruction(vm::Opcode::ConstInt, i64::MAX),
                        instruction(vm::Opcode::ConstInt, 1),
                        instruction(vm::Opcode::Add, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                ),
                (
                    "checked negation overflow",
                    vec![
                        instruction(vm::Opcode::ConstInt, i64::MIN),
                        instruction(vm::Opcode::Neg, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ],
                ),
                ("unit return", vec![instruction(vm::Opcode::Halt, 0)]),
            ];

            for (name, code) in cases {
                assert_program_parity(name, &code);
            }

            // Deterministic differential matrix: boundary values exercise both
            // ordinary results and checked-overflow status propagation.
            let operand_pairs = [
                (-1_i64, -1_i64),
                (-1, 0),
                (0, 1),
                (1, 0),
                (i64::MAX, 0),
                (i64::MIN, 0),
                (i64::MAX, 1),
                (i64::MIN, -1),
                (i64::MAX, 2),
                (i64::MIN, 1),
            ];
            let arithmetic_ops = [
                ("add", vm::Opcode::Add),
                ("sub", vm::Opcode::Sub),
                ("mul", vm::Opcode::Mul),
            ];
            let comparison_ops = [
                ("eq", vm::Opcode::Equal),
                ("lt", vm::Opcode::Less),
                ("le", vm::Opcode::LessEqual),
                ("gt", vm::Opcode::Greater),
                ("ge", vm::Opcode::GreaterEqual),
            ];

            for (pair_index, (lhs, rhs)) in operand_pairs.iter().copied().enumerate() {
                for (op_name, opcode) in arithmetic_ops {
                    let name = format!("matrix {op_name} pair {pair_index}: {lhs}, {rhs}");
                    let code = [
                        instruction(vm::Opcode::ConstInt, lhs),
                        instruction(vm::Opcode::ConstInt, rhs),
                        instruction(opcode, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ];
                    assert_program_parity(&name, &code);
                }

                for (op_name, opcode) in comparison_ops {
                    let name = format!("matrix {op_name} pair {pair_index}: {lhs}, {rhs}");
                    let code = [
                        instruction(vm::Opcode::ConstInt, lhs),
                        instruction(vm::Opcode::ConstInt, rhs),
                        instruction(opcode, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ];
                    assert_program_parity(&name, &code);
                }
            }

            for value in [i64::MIN, -1, 0, i64::MAX] {
                let name = format!("negation boundary: {value}");
                let code = [
                    instruction(vm::Opcode::ConstInt, value),
                    instruction(vm::Opcode::Neg, 0),
                    instruction(vm::Opcode::Halt, 0),
                ];
                assert_program_parity(&name, &code);
            }

            for lhs in [false, true] {
                for rhs in [false, true] {
                    let name = format!("boolean equality: {lhs} == {rhs}");
                    let code = [
                        instruction(vm::Opcode::ConstBool, (if lhs { 1 } else { 0 })),
                        instruction(vm::Opcode::ConstBool, (if rhs { 1 } else { 0 })),
                        instruction(vm::Opcode::Equal, 0),
                        instruction(vm::Opcode::Halt, 0),
                    ];
                    assert_program_parity(&name, &code);
                }

                let name = format!("boolean not: {lhs}");
                let code = [
                    instruction(vm::Opcode::ConstBool, (if lhs { 1 } else { 0 })),
                    instruction(vm::Opcode::Not, 0),
                    instruction(vm::Opcode::Halt, 0),
                ];
                assert_program_parity(&name, &code);
            }

            for (outer, inner) in [(true, true), (true, false), (false, true)] {
                let name = format!("nested branches: outer={outer}, inner={inner}");
                let code = [
                    instruction(vm::Opcode::ConstBool, (if outer { 1 } else { 0 })),
                    instruction(vm::Opcode::JumpIfFalse, 8),
                    instruction(vm::Opcode::ConstBool, (if inner { 1 } else { 0 })),
                    instruction(vm::Opcode::JumpIfFalse, 6),
                    instruction(vm::Opcode::ConstInt, 11),
                    instruction(vm::Opcode::Jump, 9),
                    instruction(vm::Opcode::ConstInt, 22),
                    instruction(vm::Opcode::Jump, 9),
                    instruction(vm::Opcode::ConstInt, 33),
                    instruction(vm::Opcode::Halt, 0),
                ];
                assert_program_parity(&name, &code);
            }

            let chained_arithmetic = [
                instruction(vm::Opcode::ConstInt, 5),
                instruction(vm::Opcode::ConstInt, 7),
                instruction(vm::Opcode::Mul, 0),
                instruction(vm::Opcode::ConstInt, 2),
                instruction(vm::Opcode::Add, 0),
                instruction(vm::Opcode::ConstInt, 3),
                instruction(vm::Opcode::Sub, 0),
                instruction(vm::Opcode::Halt, 0),
            ];
            assert_program_parity("chained arithmetic SSA values", &chained_arithmetic);
        }

        #[test]
        fn seeded_generated_expressions_match_vm_within_fixed_bounds() {
            const ARITHMETIC_CASES: usize = 64;
            const COMPARISON_CASES: usize = 32;
            const BOOLEAN_CASES: usize = 16;
            const MAX_EXPRESSION_DEPTH: usize = 3;
            const MAX_PROGRAM_INSTRUCTIONS: usize = 128;

            let mut seed = 0x5448_414e_4749_585f_u64;

            for case_index in 0..ARITHMETIC_CASES {
                let mut code = Vec::new();
                push_generated_int_expression(&mut code, &mut seed, MAX_EXPRESSION_DEPTH);
                code.push(instruction(vm::Opcode::Halt, 0));
                assert!(code.len() <= MAX_PROGRAM_INSTRUCTIONS);
                assert_program_parity(&format!("generated arithmetic expression {case_index}"), &code);
            }

            for case_index in 0..COMPARISON_CASES {
                let mut code = Vec::new();
                push_generated_bool_expression(&mut code, &mut seed, MAX_EXPRESSION_DEPTH);
                code.push(instruction(vm::Opcode::Halt, 0));
                assert!(code.len() <= MAX_PROGRAM_INSTRUCTIONS);
                assert_program_parity(&format!("generated comparison expression {case_index}"), &code);
            }

            for case_index in 0..BOOLEAN_CASES {
                let mut code = Vec::new();
                push_generated_bool_expression(&mut code, &mut seed, MAX_EXPRESSION_DEPTH);
                push_generated_bool_expression(&mut code, &mut seed, MAX_EXPRESSION_DEPTH);
                code.push(instruction(vm::Opcode::Equal, 0));
                if case_index % 2 == 0 {
                    code.push(instruction(vm::Opcode::Not, 0));
                }
                code.push(instruction(vm::Opcode::Halt, 0));
                assert!(code.len() <= MAX_PROGRAM_INSTRUCTIONS);
                assert_program_parity(&format!("generated boolean composition {case_index}"), &code);
            }
        }

        #[test]
        fn seeded_nested_merge_branch_loop_and_overflow_cfgs_match_vm() {
            const MAX_PROGRAM_INSTRUCTIONS: usize = 128;
            let mut seed = 0x4544_4745_5f43_4647_u64;
            let merge_values = [i64::MIN, i64::MAX, -23, -1, 0, 1, 9, 41];

            // Four distinct predecessors feed one merge block. Every nested
            // branch path must preserve the same stack shape and value type.
            for outer in [false, true] {
                for inner in [false, true] {
                    for alternate in [false, true] {
                        let a = merge_values[(next_seed(&mut seed) as usize) % merge_values.len()];
                        let b = merge_values[(next_seed(&mut seed) as usize) % merge_values.len()];
                        let c = merge_values[(next_seed(&mut seed) as usize) % merge_values.len()];
                        let d = merge_values[(next_seed(&mut seed) as usize) % merge_values.len()];
                        let code = [
                            instruction(vm::Opcode::ConstBool, if outer { 1 } else { 0 }),
                            instruction(vm::Opcode::JumpIfFalse, 8),
                            instruction(vm::Opcode::ConstBool, if inner { 1 } else { 0 }),
                            instruction(vm::Opcode::JumpIfFalse, 6),
                            instruction(vm::Opcode::ConstInt, a),
                            instruction(vm::Opcode::Jump, 13),
                            instruction(vm::Opcode::ConstInt, b),
                            instruction(vm::Opcode::Jump, 13),
                            instruction(vm::Opcode::ConstBool, if alternate { 1 } else { 0 }),
                            instruction(vm::Opcode::JumpIfFalse, 12),
                            instruction(vm::Opcode::ConstInt, c),
                            instruction(vm::Opcode::Jump, 13),
                            instruction(vm::Opcode::ConstInt, d),
                            instruction(vm::Opcode::Halt, 0),
                        ];
                        assert!(code.len() <= MAX_PROGRAM_INSTRUCTIONS);
                        assert_program_parity(
                            &format!("four-predecessor nested merge outer={outer} inner={inner} alternate={alternate}"),
                            &code,
                        );
                    }
                }
            }

            // The overflow operation is reachable only on one side of the
            // branch. The other side must still return its ordinary result.
            for overflow_branch in [false, true] {
                let code = [
                    instruction(vm::Opcode::ConstBool, if overflow_branch { 1 } else { 0 }),
                    instruction(vm::Opcode::JumpIfFalse, 6),
                    instruction(vm::Opcode::ConstInt, i64::MAX),
                    instruction(vm::Opcode::ConstInt, 1),
                    instruction(vm::Opcode::Add, 0),
                    instruction(vm::Opcode::Jump, 9),
                    instruction(vm::Opcode::ConstInt, 40),
                    instruction(vm::Opcode::ConstInt, 2),
                    instruction(vm::Opcode::Add, 0),
                    instruction(vm::Opcode::Halt, 0),
                ];
                assert_program_parity(
                    &format!("branch-local overflow overflow_branch={overflow_branch}"),
                    &code,
                );
            }

            // A branch either skips a bounded one-backedge loop or enters it.
            // The loop carries its integer stack value through the header and
            // exits after exactly one body execution.
            let initial_values = [i64::MIN, i64::MAX, -7, -1, 0, 1, 7, 19];
            let deltas = [-2_i64, -1, 0, 1, 2, 3, -3, 2];
            for case_index in 0..8 {
                let initial = initial_values[(next_seed(&mut seed) as usize) % initial_values.len()];
                let delta = deltas[(next_seed(&mut seed) as usize) % deltas.len()];
                for enter_loop in [false, true] {
                    let code = [
                        instruction(vm::Opcode::ConstBool, if enter_loop { 1 } else { 0 }),
                        instruction(vm::Opcode::JumpIfFalse, 10),
                        instruction(vm::Opcode::ConstInt, initial),
                        instruction(vm::Opcode::ConstBool, 1),
                        instruction(vm::Opcode::Jump, 5),
                        instruction(vm::Opcode::JumpIfFalse, 11),
                        instruction(vm::Opcode::ConstInt, delta),
                        instruction(vm::Opcode::Add, 0),
                        instruction(vm::Opcode::ConstBool, 0),
                        instruction(vm::Opcode::Jump, 5),
                        instruction(vm::Opcode::ConstInt, 77),
                        instruction(vm::Opcode::Halt, 0),
                    ];
                    assert!(code.len() <= MAX_PROGRAM_INSTRUCTIONS);
                    assert_program_parity(
                        &format!("branch-loop CFG case={case_index} enter_loop={enter_loop}"),
                        &code,
                    );
                }
            }

            // Explicit checked-overflow edges inside the loop body.
            for (initial, delta) in [(i64::MAX, 1_i64), (i64::MIN, -1_i64)] {
                let code = [
                    instruction(vm::Opcode::ConstBool, 1),
                    instruction(vm::Opcode::JumpIfFalse, 10),
                    instruction(vm::Opcode::ConstInt, initial),
                    instruction(vm::Opcode::ConstBool, 1),
                    instruction(vm::Opcode::Jump, 5),
                    instruction(vm::Opcode::JumpIfFalse, 11),
                    instruction(vm::Opcode::ConstInt, delta),
                    instruction(vm::Opcode::Add, 0),
                    instruction(vm::Opcode::ConstBool, 0),
                    instruction(vm::Opcode::Jump, 5),
                    instruction(vm::Opcode::ConstInt, 77),
                    instruction(vm::Opcode::Halt, 0),
                ];
                assert_program_parity(
                    &format!("loop-body overflow initial={initial} delta={delta}"),
                    &code,
                );
            }
        }

        #[test]
        fn seeded_generated_control_flow_matches_vm_with_fixed_bounds() {
            const BRANCH_CASES: usize = 48;
            const LOOP_CASES: usize = 32;
            const MAX_PROGRAM_INSTRUCTIONS: usize = 128;

            let mut seed = 0x4346_475f_5448_5842_u64;
            let comparison_ops = [
                vm::Opcode::Equal,
                vm::Opcode::Less,
                vm::Opcode::LessEqual,
                vm::Opcode::Greater,
                vm::Opcode::GreaterEqual,
            ];
            let values = [
                i64::MIN,
                i64::MAX,
                -19,
                -1,
                0,
                1,
                7,
                23,
            ];

            for case_index in 0..BRANCH_CASES {
                let lhs = values[(next_seed(&mut seed) as usize) % values.len()];
                let rhs = values[(next_seed(&mut seed) as usize) % values.len()];
                let then_value = values[(next_seed(&mut seed) as usize) % values.len()];
                let else_value = values[(next_seed(&mut seed) as usize) % values.len()];
                let compare = comparison_ops[(next_seed(&mut seed) as usize) % comparison_ops.len()];

                let code = [
                    instruction(vm::Opcode::ConstInt, lhs),
                    instruction(vm::Opcode::ConstInt, rhs),
                    instruction(compare, 0),
                    instruction(vm::Opcode::JumpIfFalse, 6),
                    instruction(vm::Opcode::ConstInt, then_value),
                    instruction(vm::Opcode::Jump, 7),
                    instruction(vm::Opcode::ConstInt, else_value),
                    instruction(vm::Opcode::Halt, 0),
                ];
                assert!(code.len() <= MAX_PROGRAM_INSTRUCTIONS);
                assert_program_parity(
                    &format!("generated conditional CFG {case_index}"),
                    &code,
                );
            }

            let initial_values = [i64::MIN, i64::MAX, -100, -1, 0, 1, 100];
            let deltas = [-2_i64, -1, 0, 1, 2];

            for case_index in 0..LOOP_CASES {
                let initial = initial_values[(next_seed(&mut seed) as usize) % initial_values.len()];
                let delta = deltas[(next_seed(&mut seed) as usize) % deltas.len()];
                let code = [
                    instruction(vm::Opcode::ConstInt, initial),
                    instruction(vm::Opcode::ConstBool, 1),
                    instruction(vm::Opcode::Jump, 3),
                    instruction(vm::Opcode::JumpIfFalse, 8),
                    instruction(vm::Opcode::ConstInt, delta),
                    instruction(vm::Opcode::Add, 0),
                    instruction(vm::Opcode::ConstBool, 0),
                    instruction(vm::Opcode::Jump, 3),
                    instruction(vm::Opcode::Halt, 0),
                ];
                assert!(code.len() <= MAX_PROGRAM_INSTRUCTIONS);
                assert_program_parity(
                    &format!("generated one-iteration loop CFG {case_index}"),
                    &code,
                );
            }
        }

        #[test]
        fn direct_calls_lower_and_propagate_status_at_o0_and_o2() {
            let success = direct_call_module(40, 2);
            assert_eq!(success.verify(), Ok(()));
            for optimization in ["-O0", "-O2"] {
                assert_eq!(
                    run_native_module(&success, optimization),
                    (0, 42),
                    "successful direct call at {optimization}"
                );
            }

            let overflow = direct_call_module(i64::MAX, 1);
            for optimization in ["-O0", "-O2"] {
                assert_eq!(
                    run_native_module(&overflow, optimization),
                    (13, -1_234_567_890_123_456_789),
                    "callee overflow must propagate at {optimization}"
                );
            }
        }
        #[test]
        fn typed_bool_and_unit_direct_calls_lower_correctly() {
            for optimization in ["-O0", "-O2"] {
                assert_eq!(
                    run_native_module(&bool_direct_call_module(), optimization),
                    (0, 1),
                    "Bool call result at {optimization}"
                );
                assert_eq!(
                    run_native_module(&unit_direct_call_module(), optimization),
                    (0, 42),
                    "Unit call before checked arithmetic at {optimization}"
                );
            }
        }

        #[test]
        fn direct_call_modules_match_vm_at_o0_and_o2() {
            let cases = [
                ("i64", direct_call_module(40, 2), Some(vm::Value::Int(42))),
                (
                    "bool",
                    bool_direct_call_module(),
                    Some(vm::Value::Bool(true)),
                ),
                (
                    "unit",
                    unit_direct_call_module(),
                    Some(vm::Value::Int(42)),
                ),
            ];

            for (name, module, expected) in cases {
                assert_eq!(module.verify(), Ok(()), "{name} module verification");
                let vm_result = vm::execute_module(
                    &module,
                    ir::FunctionId(0),
                    &[],
                    vm::DEFAULT_MAX_STEPS,
                )
                .expect("VM module execution should succeed");
                assert_eq!(vm_result.value, expected, "{name} VM result");

                for optimization in ["-O0", "-O2"] {
                    let native_result = run_native_module(&module, optimization);
                    let expected_output = match expected {
                        Some(vm::Value::Int(value)) => value,
                        Some(vm::Value::Bool(value)) => i64::from(value),
                        None => -1_234_567_890_123_456_789,
                    };
                    assert_eq!(
                        native_result,
                        (0, expected_output),
                        "{name} native result at {optimization}"
                    );
                }
            }

            let overflow = direct_call_module(i64::MAX, 1);
            assert_eq!(
                vm::execute_module(
                    &overflow,
                    ir::FunctionId(0),
                    &[],
                    vm::DEFAULT_MAX_STEPS,
                ),
                Err(vm::VmError::ArithmeticOverflow),
                "VM must report checked overflow from callee"
            );
            for optimization in ["-O0", "-O2"] {
                assert_eq!(
                    run_native_module(&overflow, optimization),
                    (13, -1_234_567_890_123_456_789),
                    "native must propagate callee overflow at {optimization}"
                );
            }
        }

        #[cfg(target_arch = "aarch64")]
        #[test]
        fn aarch64_native_execution_matches_vm_for_direct_calls_and_overflow() {
            for (module, expected) in [
                (direct_call_module(40, 2), (0, 42)),
                (bool_direct_call_module(), (0, 1)),
                (unit_direct_call_module(), (0, 42)),
                (
                    direct_call_module(i64::MAX, 1),
                    (13, -1_234_567_890_123_456_789),
                ),
            ] {
                let vm_result = vm::execute_module(
                    &module,
                    ir::FunctionId(0),
                    &[],
                    vm::DEFAULT_MAX_STEPS,
                );
                match expected.0 {
                    0 => assert_eq!(vm_result.expect("VM direct call succeeds").value,
                        if expected.1 == 1 { Some(vm::Value::Bool(true)) } else { Some(vm::Value::Int(expected.1)) }),
                    13 => assert_eq!(vm_result, Err(vm::VmError::ArithmeticOverflow)),
                    _ => unreachable!(),
                }
                for optimization in ["-O0", "-O2"] {
                    assert_eq!(
                        run_native_module(&module, optimization),
                        expected,
                        "AArch64 native/VM parity at {optimization}"
                    );
                }
            }
        }

    }

}
