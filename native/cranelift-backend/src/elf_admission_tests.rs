use super::{emit_object, ir, validate_elf_object};
use ir::{
    BasicBlock, BlockId, Function, FunctionId, FunctionSignature, Instruction, InstructionKind,
    Module, Terminator, ValueId, ValueType,
};

fn sample_module() -> Module {
    Module {
        functions: vec![Function {
            params: Vec::new(),
            entry: BlockId(0),
            result_type: ValueType::I64,
            blocks: vec![BasicBlock {
                id: BlockId(0),
                params: Vec::new(),
                instructions: vec![Instruction {
                    result: ValueId(0),
                    kind: InstructionKind::ConstI64(42),
                }],
                terminator: Some(Terminator::Return {
                    value: Some(ValueId(0)),
                }),
            }],
        }],
    }
}

fn sample_call_module() -> Module {
    Module {
        functions: vec![
            Function {
                params: Vec::new(),
                entry: BlockId(0),
                result_type: ValueType::I64,
                blocks: vec![BasicBlock {
                    id: BlockId(0),
                    params: Vec::new(),
                    instructions: vec![Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::Call {
                            function: FunctionId(1),
                            args: Vec::new(),
                            signature: FunctionSignature {
                                params: Vec::new(),
                                result_type: ValueType::I64,
                            },
                        },
                    }],
                    terminator: Some(Terminator::Return {
                        value: Some(ValueId(0)),
                    }),
                }],
            },
            Function {
                params: Vec::new(),
                entry: BlockId(0),
                result_type: ValueType::I64,
                blocks: vec![BasicBlock {
                    id: BlockId(0),
                    params: Vec::new(),
                    instructions: vec![Instruction {
                        result: ValueId(0),
                        kind: InstructionKind::ConstI64(7),
                    }],
                    terminator: Some(Terminator::Return {
                        value: Some(ValueId(0)),
                    }),
                }],
            },
        ],
    }
}

fn write_u16(bytes: &mut [u8], offset: usize, value: u16) {
    bytes[offset..offset + 2].copy_from_slice(&value.to_le_bytes());
}

fn write_u64(bytes: &mut [u8], offset: usize, value: u64) {
    bytes[offset..offset + 8].copy_from_slice(&value.to_le_bytes());
}

#[test]
fn admission_accepts_emitted_objects_for_both_supported_linux_architectures() {
    for (target, machine) in [
        ("x86_64-unknown-linux-gnu", 62),
        ("aarch64-unknown-linux-gnu", 183),
    ] {
        let artifact = emit_object(&sample_module(), target).expect("emit target object");
        validate_elf_object(artifact.bytes(), machine).expect("admit emitted object");
    }
}

#[test]
fn admission_rejects_section_header_offset_outside_the_object() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    write_u64(&mut bytes, 40, u64::MAX);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_truncated_section_header_table() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    let truncated_offset = (bytes.len() - 1) as u64;
    write_u64(&mut bytes, 40, truncated_offset);
    write_u16(&mut bytes, 58, 64);
    write_u16(&mut bytes, 60, 1);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_impossible_section_count() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    write_u16(&mut bytes, 60, u16::MAX);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_unsupported_elf_header_size() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    write_u16(&mut bytes, 52, 63);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_unsupported_section_header_entry_size() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    write_u16(&mut bytes, 58, 56);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_out_of_range_section_name_table_index() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    let section_count = u16::from_le_bytes([bytes[60], bytes[61]]);
    write_u16(&mut bytes, 62, section_count);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

fn mutate_section_flags(bytes: &mut [u8], section_kind: object::SectionKind, flags: u64) {
    use object::{Object, ObjectSection};

    let file = object::File::parse(&*bytes).expect("parse emitted ELF");
    let section_index = file
        .sections()
        .find(|section| section.kind() == section_kind)
        .expect("find section to mutate")
        .index()
        .0;
    let table_offset =
        u64::from_le_bytes(bytes[40..48].try_into().expect("ELF e_shoff field")) as usize;
    let flags_offset = table_offset + section_index * 64 + 8;
    let original = u64::from_le_bytes(
        bytes[flags_offset..flags_offset + 8]
            .try_into()
            .expect("ELF sh_flags field"),
    );
    bytes[flags_offset..flags_offset + 8].copy_from_slice(&(original | flags).to_le_bytes());
}

#[test]
fn admission_rejects_writable_executable_sections() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    mutate_section_flags(&mut bytes, object::SectionKind::Text, 0x1 | 0x4);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_thread_local_storage_sections() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    mutate_section_flags(&mut bytes, object::SectionKind::Text, 0x400);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_objects_above_the_size_limit() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = vec![0; 16 * 1024 * 1024 + 1];
    bytes[..artifact.bytes().len()].copy_from_slice(artifact.bytes());

    assert!(validate_elf_object(&bytes, 62).is_err());
}

fn emitted_object_inventory(module: &Module, target: &str) -> String {
    use object::{Object, ObjectSection, ObjectSymbol};
    use std::fmt::Write as _;

    let artifact = emit_object(module, target).expect("emit inventory object");
    let file = object::File::parse(artifact.bytes()).expect("parse inventory object");
    let mut inventory = String::new();

    writeln!(&mut inventory, "target={target}").unwrap();
    writeln!(&mut inventory, "format={:?}", file.format()).unwrap();
    writeln!(&mut inventory, "architecture={:?}", file.architecture()).unwrap();
    writeln!(&mut inventory, "kind={:?}", file.kind()).unwrap();

    for section in file.sections() {
        writeln!(
            &mut inventory,
            "section index={} name={:?} kind={:?} flags={:?} size={} align={}",
            section.index().0,
            section.name().unwrap_or("<invalid-name>"),
            section.kind(),
            section.flags(),
            section.size(),
            section.align()
        )
        .unwrap();

        for (offset, relocation) in section.relocations() {
            writeln!(
                &mut inventory,
                "  relocation offset={offset:#x} kind={:?} encoding={:?} flags={:?} size={} target={:?} addend={} implicit={}",
                relocation.kind(),
                relocation.encoding(),
                relocation.flags(),
                relocation.size(),
                relocation.target(),
                relocation.addend(),
                relocation.has_implicit_addend()
            )
            .unwrap();
        }
    }

    for symbol in file.symbols() {
        writeln!(
            &mut inventory,
            "symbol index={} name={:?} kind={:?} scope={:?} section={:?} undefined={} definition={} weak={} size={}",
            symbol.index().0,
            symbol.name().unwrap_or("<invalid-name>"),
            symbol.kind(),
            symbol.scope(),
            symbol.section(),
            symbol.is_undefined(),
            symbol.is_definition(),
            symbol.is_weak(),
            symbol.size()
        )
        .unwrap();
    }

    inventory
}

#[test]
fn emitted_elf_symbol_and_relocation_inventory_is_reviewed_for_both_targets() {
    const EXPECTED_X86_64: &str = r#"target=x86_64-unknown-linux-gnu
format=Elf
architecture=X86_64
kind=Relocatable
section index=1 name=".text" kind=Text flags=Elf { sh_type: 1, sh_flags: 0x6 } size=37 align=1
section index=2 name=".note.GNU-stack" kind=Other flags=Elf { sh_type: 1, sh_flags: 0 } size=0 align=1
section index=3 name=".symtab" kind=Metadata flags=Elf { sh_type: 2, sh_flags: 0 } size=72 align=8
section index=4 name=".strtab" kind=Metadata flags=Elf { sh_type: 3, sh_flags: 0 } size=38 align=1
section index=5 name=".shstrtab" kind=Metadata flags=Elf { sh_type: 3, sh_flags: 0 } size=49 align=1
symbol index=1 name="thangix_native_backend" kind=File scope=Compilation section=None undefined=false definition=false weak=false size=0
symbol index=2 name="thangix_entry" kind=Text scope=Dynamic section=Section(SectionIndex(1)) undefined=false definition=true weak=false size=37
"#;
    const EXPECTED_AARCH64: &str = r#"target=aarch64-unknown-linux-gnu
format=Elf
architecture=Aarch64
kind=Relocatable
section index=1 name=".text" kind=Text flags=Elf { sh_type: 1, sh_flags: 0x6 } size=28 align=4
section index=2 name=".note.GNU-stack" kind=Other flags=Elf { sh_type: 1, sh_flags: 0 } size=0 align=1
section index=3 name=".symtab" kind=Metadata flags=Elf { sh_type: 2, sh_flags: 0 } size=72 align=8
section index=4 name=".strtab" kind=Metadata flags=Elf { sh_type: 3, sh_flags: 0 } size=38 align=1
section index=5 name=".shstrtab" kind=Metadata flags=Elf { sh_type: 3, sh_flags: 0 } size=49 align=1
symbol index=1 name="thangix_native_backend" kind=File scope=Compilation section=None undefined=false definition=false weak=false size=0
symbol index=2 name="thangix_entry" kind=Text scope=Dynamic section=Section(SectionIndex(1)) undefined=false definition=true weak=false size=28
"#;
    const EXPECTED_X86_64_CALLS: &str = r#"target=x86_64-unknown-linux-gnu
format=Elf
architecture=X86_64
kind=Relocatable
section index=1 name=".text" kind=Text flags=Elf { sh_type: 1, sh_flags: 0x6 } size=138 align=1
  relocation offset=0x1e kind=PltRelative encoding=X86Branch flags=Elf { r_type: 4 } size=32 target=Symbol(SymbolIndex(2)) addend=-4 implicit=false
section index=2 name=".rela.text" kind=Metadata flags=Elf { sh_type: 4, sh_flags: 0x40 } size=24 align=8
section index=3 name=".note.GNU-stack" kind=Other flags=Elf { sh_type: 1, sh_flags: 0 } size=0 align=1
section index=4 name=".symtab" kind=Metadata flags=Elf { sh_type: 2, sh_flags: 0 } size=96 align=8
section index=5 name=".strtab" kind=Metadata flags=Elf { sh_type: 3, sh_flags: 0 } size=57 align=1
section index=6 name=".shstrtab" kind=Metadata flags=Elf { sh_type: 3, sh_flags: 0 } size=54 align=1
symbol index=1 name="thangix_native_backend" kind=File scope=Compilation section=None undefined=false definition=false weak=false size=0
symbol index=2 name="thangix_function_1" kind=Text scope=Compilation section=Section(SectionIndex(1)) undefined=false definition=true weak=false size=37
symbol index=3 name="thangix_entry" kind=Text scope=Dynamic section=Section(SectionIndex(1)) undefined=false definition=true weak=false size=101
"#;
    const EXPECTED_AARCH64_CALLS: &str = r#"target=aarch64-unknown-linux-gnu
format=Elf
architecture=Aarch64
kind=Relocatable
section index=1 name=".text" kind=Text flags=Elf { sh_type: 1, sh_flags: 0x6 } size=132 align=4
  relocation offset=0x1c kind=PltRelative encoding=AArch64Call flags=Elf { r_type: 283 } size=26 target=Symbol(SymbolIndex(2)) addend=0 implicit=false
section index=2 name=".rela.text" kind=Metadata flags=Elf { sh_type: 4, sh_flags: 0x40 } size=24 align=8
section index=3 name=".note.GNU-stack" kind=Other flags=Elf { sh_type: 1, sh_flags: 0 } size=0 align=1
section index=4 name=".symtab" kind=Metadata flags=Elf { sh_type: 2, sh_flags: 0 } size=96 align=8
section index=5 name=".strtab" kind=Metadata flags=Elf { sh_type: 3, sh_flags: 0 } size=57 align=1
section index=6 name=".shstrtab" kind=Metadata flags=Elf { sh_type: 3, sh_flags: 0 } size=54 align=1
symbol index=1 name="thangix_native_backend" kind=File scope=Compilation section=None undefined=false definition=false weak=false size=0
symbol index=2 name="thangix_function_1" kind=Text scope=Compilation section=Section(SectionIndex(1)) undefined=false definition=true weak=false size=28
symbol index=3 name="thangix_entry" kind=Text scope=Dynamic section=Section(SectionIndex(1)) undefined=false definition=true weak=false size=104
"#;

    let x86_64 = emitted_object_inventory(&sample_module(), "x86_64-unknown-linux-gnu");
    let aarch64 = emitted_object_inventory(&sample_module(), "aarch64-unknown-linux-gnu");
    let x86_64_calls = emitted_object_inventory(&sample_call_module(), "x86_64-unknown-linux-gnu");
    let aarch64_calls =
        emitted_object_inventory(&sample_call_module(), "aarch64-unknown-linux-gnu");

    assert_eq!(x86_64, EXPECTED_X86_64, "review x86-64 ELF inventory");
    assert_eq!(aarch64, EXPECTED_AARCH64, "review AArch64 ELF inventory");
    assert_eq!(
        x86_64_calls, EXPECTED_X86_64_CALLS,
        "review x86-64 ELF inventory with a direct call"
    );
    assert_eq!(
        aarch64_calls, EXPECTED_AARCH64_CALLS,
        "review AArch64 ELF inventory with a direct call"
    );
}

fn relocation_info_offset(bytes: &[u8]) -> usize {
    use object::{Object, ObjectSection};

    let file = object::File::parse(bytes).expect("parse emitted ELF");
    let relocation_section = file
        .sections()
        .find(|section| section.name().ok() == Some(".rela.text"))
        .expect("find .rela.text section");
    let section_index = relocation_section.index().0;
    let table_offset =
        u64::from_le_bytes(bytes[40..48].try_into().expect("ELF e_shoff field")) as usize;
    let section_header = table_offset + section_index * 64;
    let data_offset = u64::from_le_bytes(
        bytes[section_header + 24..section_header + 32]
            .try_into()
            .expect("ELF sh_offset field"),
    ) as usize;
    let data_size = u64::from_le_bytes(
        bytes[section_header + 32..section_header + 40]
            .try_into()
            .expect("ELF sh_size field"),
    );
    assert!(data_size >= 24, "expected at least one ELF64 RELA record");
    data_offset + 8
}

fn mutate_relocation_type(bytes: &mut [u8], relocation_type: u32) {
    let info_offset = relocation_info_offset(bytes);
    let original = u64::from_le_bytes(
        bytes[info_offset..info_offset + 8]
            .try_into()
            .expect("ELF r_info field"),
    );
    let symbol_index = original >> 32;
    let changed = (symbol_index << 32) | u64::from(relocation_type);
    bytes[info_offset..info_offset + 8].copy_from_slice(&changed.to_le_bytes());
}

fn mutate_relocation_symbol_index(bytes: &mut [u8], symbol_index: u32) {
    let info_offset = relocation_info_offset(bytes);
    let original = u64::from_le_bytes(
        bytes[info_offset..info_offset + 8]
            .try_into()
            .expect("ELF r_info field"),
    );
    let relocation_type = original as u32;
    let changed = (u64::from(symbol_index) << 32) | u64::from(relocation_type);
    bytes[info_offset..info_offset + 8].copy_from_slice(&changed.to_le_bytes());
}

fn mutate_symbol_section_index(bytes: &mut [u8], symbol_name: &str, section_index: u16) {
    use object::{Object, ObjectSection, ObjectSymbol};

    let file = object::File::parse(&*bytes).expect("parse emitted ELF");
    let symbol_index = file
        .symbols()
        .find(|symbol| symbol.name().ok() == Some(symbol_name))
        .expect("find symbol to mutate")
        .index()
        .0;
    let symbol_table = file
        .sections()
        .find(|section| section.name().ok() == Some(".symtab"))
        .expect("find .symtab section");
    let table_offset =
        u64::from_le_bytes(bytes[40..48].try_into().expect("ELF e_shoff field")) as usize;
    let symbol_table_header = table_offset + symbol_table.index().0 * 64;
    let symbol_table_offset = u64::from_le_bytes(
        bytes[symbol_table_header + 24..symbol_table_header + 32]
            .try_into()
            .expect("ELF symtab sh_offset field"),
    ) as usize;
    let symbol_entry_size = u64::from_le_bytes(
        bytes[symbol_table_header + 56..symbol_table_header + 64]
            .try_into()
            .expect("ELF symtab sh_entsize field"),
    ) as usize;
    let section_index_offset = symbol_table_offset + symbol_index * symbol_entry_size + 6;
    bytes[section_index_offset..section_index_offset + 2]
        .copy_from_slice(&section_index.to_le_bytes());
}

#[test]
fn admission_rejects_unsupported_relocation_types_on_both_architectures() {
    for (target, machine, unsupported_type) in [
        ("x86_64-unknown-linux-gnu", 62, 1_u32),
        ("aarch64-unknown-linux-gnu", 183, 257_u32),
    ] {
        let artifact = emit_object(&sample_call_module(), target).expect("emit call object");
        let mut bytes = artifact.bytes().to_vec();
        mutate_relocation_type(&mut bytes, unsupported_type);

        assert!(
            validate_elf_object(&bytes, machine).is_err(),
            "unsupported relocation type {unsupported_type} must be rejected for {target}"
        );
    }
}

#[test]
fn admission_rejects_undefined_internal_call_targets() {
    let artifact = emit_object(&sample_call_module(), "x86_64-unknown-linux-gnu")
        .expect("emit x86-64 call object");
    let mut bytes = artifact.bytes().to_vec();
    mutate_symbol_section_index(&mut bytes, "thangix_function_1", 0);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_relocations_to_the_undefined_null_symbol() {
    let artifact = emit_object(&sample_call_module(), "x86_64-unknown-linux-gnu")
        .expect("emit x86-64 call object");
    let mut bytes = artifact.bytes().to_vec();
    mutate_relocation_symbol_index(&mut bytes, 0);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

fn mutate_relocation_addend(bytes: &mut [u8], addend: i64) {
    let addend_offset = relocation_info_offset(bytes) + 8;
    bytes[addend_offset..addend_offset + 8].copy_from_slice(&addend.to_le_bytes());
}

#[test]
fn admission_rejects_relocations_to_non_function_symbols() {
    let artifact = emit_object(&sample_call_module(), "x86_64-unknown-linux-gnu")
        .expect("emit x86-64 call object");
    let mut bytes = artifact.bytes().to_vec();
    mutate_relocation_symbol_index(&mut bytes, 1);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_call_relocations_with_unexpected_addends_on_both_architectures() {
    for (target, machine) in [
        ("x86_64-unknown-linux-gnu", 62),
        ("aarch64-unknown-linux-gnu", 183),
    ] {
        let artifact = emit_object(&sample_call_module(), target).expect("emit call object");
        let mut bytes = artifact.bytes().to_vec();
        mutate_relocation_addend(&mut bytes, 1);

        assert!(
            validate_elf_object(&bytes, machine).is_err(),
            "unexpected relocation addend must be rejected for {target}"
        );
    }
}

fn section_header_offset(bytes: &[u8], section_name: &str) -> usize {
    use object::{Object, ObjectSection};

    let file = object::File::parse(bytes).expect("parse emitted ELF");
    let section_index = file
        .sections()
        .find(|section| section.name().ok() == Some(section_name))
        .expect("find section to mutate")
        .index()
        .0;
    let table_offset =
        u64::from_le_bytes(bytes[40..48].try_into().expect("ELF e_shoff field")) as usize;
    table_offset + section_index * 64
}

fn mutate_section_type_by_name(bytes: &mut [u8], section_name: &str, section_type: u32) {
    let header = section_header_offset(bytes, section_name);
    bytes[header + 4..header + 8].copy_from_slice(&section_type.to_le_bytes());
}

fn mutate_named_section_flags(bytes: &mut [u8], section_name: &str, flags: u64) {
    let header = section_header_offset(bytes, section_name);
    let original = u64::from_le_bytes(
        bytes[header + 8..header + 16]
            .try_into()
            .expect("ELF sh_flags field"),
    );
    bytes[header + 8..header + 16].copy_from_slice(&(original | flags).to_le_bytes());
}

fn rename_section(bytes: &mut [u8], old_name: &str, new_name: &str) {
    let header = section_header_offset(bytes, old_name);
    let name_offset = u32::from_le_bytes(
        bytes[header..header + 4]
            .try_into()
            .expect("ELF sh_name field"),
    ) as usize;
    let table_header = section_header_offset(bytes, ".shstrtab");
    let data_offset = u64::from_le_bytes(
        bytes[table_header + 24..table_header + 32]
            .try_into()
            .expect("ELF shstrtab offset"),
    ) as usize;
    let old_length = old_name.len();
    assert!(new_name.len() <= old_length, "replacement name must fit");
    let start = data_offset + name_offset;
    bytes[start..start + new_name.len()].copy_from_slice(new_name.as_bytes());
    bytes[start + new_name.len()] = 0;
}

#[test]
fn admission_rejects_executable_gnu_stack_sections() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    mutate_named_section_flags(&mut bytes, ".note.GNU-stack", 0x4);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_constructor_and_destructor_sections() {
    for section_name in [".init_array", ".fini_array", ".preinit_array"] {
        let artifact =
            emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
        let mut bytes = artifact.bytes().to_vec();
        rename_section(&mut bytes, ".note.GNU-stack", section_name);

        assert!(
            validate_elf_object(&bytes, 62).is_err(),
            "constructor/destructor section {section_name} must be rejected"
        );
    }
}

#[test]
fn admission_rejects_forbidden_elf_section_types() {
    for section_type in [6_u32, 14, 15, 16] {
        let artifact =
            emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
        let mut bytes = artifact.bytes().to_vec();
        mutate_section_type_by_name(&mut bytes, ".note.GNU-stack", section_type);

        assert!(
            validate_elf_object(&bytes, 62).is_err(),
            "forbidden ELF section type {section_type} must be rejected"
        );
    }
}


fn mutate_section_header_u32(
    bytes: &mut [u8],
    section_name: &str,
    field_offset: usize,
    value: u32,
) {
    let header = section_header_offset(bytes, section_name);
    bytes[header + field_offset..header + field_offset + 4].copy_from_slice(&value.to_le_bytes());
}

fn mutate_section_header_u64(
    bytes: &mut [u8],
    section_name: &str,
    field_offset: usize,
    value: u64,
) {
    let header = section_header_offset(bytes, section_name);
    bytes[header + field_offset..header + field_offset + 8].copy_from_slice(&value.to_le_bytes());
}

#[test]
fn admission_rejects_symbol_table_link_to_the_wrong_string_table() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    let wrong_link = section_header_offset(&bytes, ".shstrtab");
    let table_offset = u64::from_le_bytes(bytes[40..48].try_into().expect("ELF e_shoff")) as usize;
    let wrong_index = ((wrong_link - table_offset) / 64) as u32;
    mutate_section_header_u32(&mut bytes, ".symtab", 40, wrong_index);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_symbol_table_with_invalid_first_global_symbol_index() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    mutate_section_header_u32(&mut bytes, ".symtab", 44, 0);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_symbol_table_with_invalid_entry_size() {
    let artifact =
        emit_object(&sample_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    mutate_section_header_u64(&mut bytes, ".symtab", 56, 8);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_relocation_section_with_wrong_symbol_table_link() {
    let artifact =
        emit_object(&sample_call_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    let wrong_link = section_header_offset(&bytes, ".strtab");
    let table_offset = u64::from_le_bytes(bytes[40..48].try_into().expect("ELF e_shoff")) as usize;
    let wrong_index = ((wrong_link - table_offset) / 64) as u32;
    mutate_section_header_u32(&mut bytes, ".rela.text", 40, wrong_index);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_relocation_section_with_wrong_target_section_index() {
    let artifact =
        emit_object(&sample_call_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    let wrong_link = section_header_offset(&bytes, ".symtab");
    let table_offset = u64::from_le_bytes(bytes[40..48].try_into().expect("ELF e_shoff")) as usize;
    let wrong_index = ((wrong_link - table_offset) / 64) as u32;
    mutate_section_header_u32(&mut bytes, ".rela.text", 44, wrong_index);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

#[test]
fn admission_rejects_relocation_section_with_invalid_entry_size() {
    let artifact =
        emit_object(&sample_call_module(), "x86_64-unknown-linux-gnu").expect("emit x86-64 object");
    let mut bytes = artifact.bytes().to_vec();
    mutate_section_header_u64(&mut bytes, ".rela.text", 56, 8);

    assert!(validate_elf_object(&bytes, 62).is_err());
}

fn next_mutation_value(state: &mut u64) -> u64 {
    *state ^= *state << 13;
    *state ^= *state >> 7;
    *state ^= *state << 17;
    *state
}

#[test]
fn admission_survives_bounded_deterministic_mutation_corpus() {
    for (target, machine) in [
        ("x86_64-unknown-linux-gnu", 62),
        ("aarch64-unknown-linux-gnu", 183),
    ] {
        let artifact = emit_object(&sample_call_module(), target).expect("emit seed object");
        let seed = artifact.bytes();
        let mut state = 0x7a31_9d4b_2c85_f601_u64;

        for _ in 0..256 {
            let mut candidate = seed.to_vec();
            let mutation_count = (next_mutation_value(&mut state) % 12 + 1) as usize;
            for _ in 0..mutation_count {
                let offset = (next_mutation_value(&mut state) as usize) % candidate.len();
                let mask = (next_mutation_value(&mut state) >> 32) as u8 | 1;
                candidate[offset] ^= mask;
            }

            let _ = validate_elf_object(&candidate, machine);
        }

        for length in [
            0_usize, 1, 2, 3, 4, 8, 15, 16, 32, 51, 52, 63, 64, 65, 127, 128, 255, 256, 512, 1024,
            4096,
        ] {
            let mut candidate = vec![0_u8; length];
            for byte in &mut candidate {
                *byte = next_mutation_value(&mut state) as u8;
            }
            let _ = validate_elf_object(&candidate, machine);
        }
    }
}
