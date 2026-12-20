use std::error::Error;
use std::str::FromStr;

use cranelift_codegen::ir::{types, AbiParam, InstBuilder};
use cranelift_codegen::isa;
use cranelift_codegen::settings::{self, Configurable};
use cranelift_frontend::{FunctionBuilder, FunctionBuilderContext};
use cranelift_module::{default_libcall_names, Linkage, Module};
use cranelift_object::{ObjectBuilder, ObjectModule};
use target_lexicon::Triple;

const TARGET: &str = "x86_64-unknown-linux-gnu";

fn emit_probe_object() -> Result<Vec<u8>, Box<dyn Error>> {
    let mut flag_builder = settings::builder();
    flag_builder.set("is_pic", "true")?;
    let flags = settings::Flags::new(flag_builder);

    let target = Triple::from_str(TARGET).expect("static target triple must parse");
    let isa_builder = isa::lookup(target)?;
    let isa = isa_builder.finish(flags)?;

    let object_builder = ObjectBuilder::new(
        isa,
        "thangix_backend_probe".to_owned(),
        default_libcall_names(),
    )?;
    let mut module = ObjectModule::new(object_builder);

    let mut signature = module.make_signature();
    signature.returns.push(AbiParam::new(types::I64));
    let function_id =
        module.declare_function("thangix_backend_probe", Linkage::Export, &signature)?;

    let mut context = module.make_context();
    context.func.signature = signature;
    let mut builder_context = FunctionBuilderContext::new();
    {
        let mut builder = FunctionBuilder::new(&mut context.func, &mut builder_context);
        let entry = builder.create_block();
        builder.append_block_params_for_function_params(entry);
        builder.switch_to_block(entry);
        builder.seal_block(entry);

        let lhs = builder.ins().iconst(types::I64, 40);
        let rhs = builder.ins().iconst(types::I64, 2);
        let result = builder.ins().iadd(lhs, rhs);
        builder.ins().return_(&[result]);
        builder.finalize(module.target_config());
    }

    module.define_function(function_id, &mut context)?;
    module.clear_context(&mut context);
    let product = module.finish();
    Ok(product.object.write()?)
}

fn validate_x86_64_elf_relocatable(bytes: &[u8]) -> Result<(), &'static str> {
    if bytes.len() < 64 || &bytes[..4] != b"\x7fELF" {
        return Err("output is not an ELF object");
    }
    if bytes[4] != 2 || bytes[5] != 1 {
        return Err("output is not little-endian ELF64");
    }
    let object_type = u16::from_le_bytes([bytes[16], bytes[17]]);
    let machine = u16::from_le_bytes([bytes[18], bytes[19]]);
    if object_type != 1 {
        return Err("ELF output is not relocatable (ET_REL)");
    }
    if machine != 62 {
        return Err("ELF output is not x86-64");
    }
    Ok(())
}

fn main() -> Result<(), Box<dyn Error>> {
    let output = std::env::args()
        .nth(1)
        .unwrap_or_else(|| "thangix_backend_probe.o".to_owned());
    let bytes = emit_probe_object()?;
    validate_x86_64_elf_relocatable(&bytes)?;
    std::fs::write(&output, &bytes)?;
    println!("emitted {TARGET} ELF relocatable object: {output} ({} bytes)", bytes.len());
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn emits_x86_64_elf_relocatable_object_on_any_supported_host() {
        let bytes = emit_probe_object().expect("Cranelift object emission must succeed");
        validate_x86_64_elf_relocatable(&bytes).expect("object header must match target");
    }

    #[test]
    fn rejects_non_elf_and_non_relocatable_headers() {
        assert_eq!(
            validate_x86_64_elf_relocatable(b"not an ELF object"),
            Err("output is not an ELF object")
        );

        let mut executable_header = vec![0_u8; 64];
        executable_header[..4].copy_from_slice(b"\x7fELF");
        executable_header[4] = 2;
        executable_header[5] = 1;
        executable_header[16..18].copy_from_slice(&2_u16.to_le_bytes());
        executable_header[18..20].copy_from_slice(&62_u16.to_le_bytes());
        assert_eq!(
            validate_x86_64_elf_relocatable(&executable_header),
            Err("ELF output is not relocatable (ET_REL)")
        );
    }
}
