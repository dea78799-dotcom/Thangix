use std::error::Error;
use std::fs;
use std::path::PathBuf;

use cranelift_codegen::ir::{types, AbiParam, InstBuilder, Signature, UserFuncName};
use cranelift_codegen::isa;
use cranelift_codegen::settings;
use cranelift_codegen::Context;
use cranelift_frontend::{FunctionBuilder, FunctionBuilderContext};
use cranelift_module::{default_libcall_names, Linkage, Module};
use cranelift_object::{ObjectBuilder, ObjectModule};

const TARGET_TRIPLE: &str = "x86_64-unknown-linux-gnu";
const FUNCTION_NAME: &str = "thangix_spike_answer";

fn emit_object() -> Result<Vec<u8>, Box<dyn Error>> {
    let isa_builder = isa::lookup_by_name(TARGET_TRIPLE)?;
    let isa = isa_builder.finish(settings::Flags::new(settings::builder()))?;
    let builder = ObjectBuilder::new(isa, "thangix_backend_spike", default_libcall_names())?;
    let mut module = ObjectModule::new(builder);

    let signature = Signature {
        params: vec![],
        returns: vec![AbiParam::new(types::I64)],
        ..Signature::new(module.target_config().default_call_conv)
    };
    let function_id = module.declare_function(FUNCTION_NAME, Linkage::Export, &signature)?;

    let mut context = Context::new();
    context.func = cranelift_codegen::ir::Function::with_name_signature(
        UserFuncName::user(0, function_id.as_u32()),
        signature,
    );
    let mut builder_context = FunctionBuilderContext::new();
    {
        let mut function = FunctionBuilder::new(&mut context.func, &mut builder_context);
        let entry = function.create_block();
        function.switch_to_block(entry);
        let answer = function.ins().iconst(types::I64, 42);
        function.ins().return_(&[answer]);
        function.seal_all_blocks();
        function.finalize(module.target_config());
    }

    module.define_function(function_id, &mut context)?;
    Ok(module.finish().emit()?)
}

fn validate_x86_64_elf(bytes: &[u8]) -> Result<(), Box<dyn Error>> {
    if bytes.len() < 64 || &bytes[0..4] != b"\\x7fELF" {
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
    fn emits_x86_64_elf_relocatable_object() {
        let bytes = emit_object().expect("Cranelift object emission succeeds");
        validate_x86_64_elf(&bytes).expect("object header matches requested target");
        assert!(bytes.len() > 64);
    }
}
