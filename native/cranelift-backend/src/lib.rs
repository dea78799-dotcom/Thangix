//! Cranelift object emission for verified Thangix core IR.
//!
//! The core crate remains dependency-free. This adapter owns all Cranelift
//! dependencies and accepts only the target-independent IR exposed by core.

pub mod ir {
    pub use thangix_core::ir::*;
}

/// Stable exported symbol used to enter a compiled Thangix IR module.
pub const ENTRY_SYMBOL: &str = "thangix_entry";

mod manifest;
pub use manifest::{AbiVersion, ArtifactManifest};

#[path = "lowering.rs"]
mod lowering;

use cranelift_codegen::{isa, settings};
use cranelift_module::default_libcall_names;
use cranelift_object::{ObjectBuilder, ObjectModule};

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BackendError {
    InvalidModule(String),
    BytecodeDecode(String),
    BytecodeLowering(String),
    UnsupportedTarget(String),
    Backend(String),
    InvalidArtifact(String),
    InvalidManifest(String),
}

impl std::fmt::Display for BackendError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(formatter, "{self:?}")
    }
}

impl std::error::Error for BackendError {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ObjectArtifact {
    target_triple: String,
    bytes: Vec<u8>,
}

impl ObjectArtifact {
    pub fn target_triple(&self) -> &str {
        &self.target_triple
    }

    pub fn bytes(&self) -> &[u8] {
        &self.bytes
    }

    pub fn into_bytes(self) -> Vec<u8> {
        self.bytes
    }
}

/// Decode THXB v1 bytecode, build verified core IR, and emit a relocatable ELF object.
///
/// This is the supported native compilation path for the current bytecode frontend.
/// It deliberately does not execute the artifact or alter the VM runtime path.
pub fn emit_bytecode_object(
    bytecode: &[u8],
    target_triple: &str,
) -> Result<ObjectArtifact, BackendError> {
    let decoded = thangix_core::bytecode::decode_program(bytecode)
        .map_err(|error| BackendError::BytecodeDecode(error.to_string()))?;
    let function = thangix_core::ir_builder::build_ir(&decoded)
        .map_err(|error| BackendError::BytecodeLowering(error.to_string()))?;
    let module = ir::Module {
        functions: vec![function],
    };
    emit_object(&module, target_triple)
}

/// Verify a complete core IR module and emit a relocatable ELF object.
///
/// V1 supports only the x86-64 and AArch64 Linux ELF targets. It does not load
/// or execute the resulting object and never allocates executable memory.
pub fn emit_object(
    source: &ir::Module,
    target_triple: &str,
) -> Result<ObjectArtifact, BackendError> {
    source
        .verify()
        .map_err(|error| BackendError::InvalidModule(format!("{error:?}")))?;

    let expected_machine = match target_triple {
        "x86_64-unknown-linux-gnu" => 62_u16,
        "aarch64-unknown-linux-gnu" => 183_u16,
        other => return Err(BackendError::UnsupportedTarget(other.to_owned())),
    };

    let isa_builder = isa::lookup_by_name(target_triple)
        .map_err(|error| BackendError::Backend(error.to_string()))?;
    let isa = isa_builder
        .finish(settings::Flags::new(settings::builder()))
        .map_err(|error| BackendError::Backend(error.to_string()))?;
    let builder = ObjectBuilder::new(isa, "thangix_native_backend", default_libcall_names())
        .map_err(|error| BackendError::Backend(error.to_string()))?;
    let mut module = ObjectModule::new(builder);

    lowering::define_module(&mut module, source)
        .map_err(|error| BackendError::Backend(error.to_string()))?;
    let bytes = module
        .finish()
        .emit()
        .map_err(|error| BackendError::Backend(error.to_string()))?;

    validate_elf_object(&bytes, expected_machine)?;

    Ok(ObjectArtifact {
        target_triple: target_triple.to_owned(),
        bytes,
    })
}

const MAX_ELF_OBJECT_SIZE: usize = 16 * 1024 * 1024;
const MAX_ELF_SECTIONS: usize = 4_096;
const MAX_ELF_SYMBOLS: usize = 65_536;
const MAX_ELF_RELOCATIONS: usize = 131_072;

/// Perform cheap, fixed-offset bounds checks before handing untrusted bytes to
/// the maintained ELF parser. Extended section numbering is deliberately not
/// accepted by this restricted relocatable-object format.
fn preflight_elf_header(bytes: &[u8]) -> Result<(), BackendError> {
    if bytes.len() < 64 || &bytes[0..4] != b"\x7fELF" {
        return Err(BackendError::InvalidArtifact(
            "object does not contain a complete ELF header".to_owned(),
        ));
    }
    if bytes.len() > MAX_ELF_OBJECT_SIZE {
        return Err(BackendError::InvalidArtifact(
            "ELF object exceeds the 16 MiB admission limit".to_owned(),
        ));
    }
    if bytes[4] != 2 || bytes[5] != 1 {
        return Err(BackendError::InvalidArtifact(
            "object is not 64-bit little-endian ELF".to_owned(),
        ));
    }
    if u16::from_le_bytes([bytes[16], bytes[17]]) != 1 {
        return Err(BackendError::InvalidArtifact(
            "ELF artifact is not relocatable".to_owned(),
        ));
    }

    let header_size = u16::from_le_bytes([bytes[52], bytes[53]]);
    let section_entry_size = u16::from_le_bytes([bytes[58], bytes[59]]);
    let section_count = u16::from_le_bytes([bytes[60], bytes[61]]);
    let section_name_index = u16::from_le_bytes([bytes[62], bytes[63]]);
    let section_table_offset = u64::from_le_bytes(
        bytes[40..48]
            .try_into()
            .expect("fixed ELF header field has exact length"),
    );

    if header_size != 64 || section_entry_size != 64 || section_count == 0 {
        return Err(BackendError::InvalidArtifact(
            "ELF header uses unsupported header or section-table dimensions".to_owned(),
        ));
    }
    if usize::from(section_count) > MAX_ELF_SECTIONS {
        return Err(BackendError::InvalidArtifact(
            "ELF section count exceeds the admission limit".to_owned(),
        ));
    }
    if section_name_index != 0 && section_name_index >= section_count {
        return Err(BackendError::InvalidArtifact(
            "ELF section-name table index is out of range".to_owned(),
        ));
    }

    let table_size = u64::from(section_count)
        .checked_mul(u64::from(section_entry_size))
        .ok_or_else(|| {
            BackendError::InvalidArtifact("ELF section table size overflow".to_owned())
        })?;
    let table_end = section_table_offset
        .checked_add(table_size)
        .ok_or_else(|| {
            BackendError::InvalidArtifact("ELF section table offset overflow".to_owned())
        })?;
    if section_table_offset < 64 || section_table_offset % 8 != 0 || table_end > bytes.len() as u64
    {
        return Err(BackendError::InvalidArtifact(
            "ELF section-header table is outside the object".to_owned(),
        ));
    }

    Ok(())
}

fn elf_section_header_field_offset(
    bytes: &[u8],
    section_index: usize,
    field_offset: usize,
    field_size: usize,
) -> Result<usize, BackendError> {
    let table_offset = usize::try_from(u64::from_le_bytes(
        bytes[40..48]
            .try_into()
            .expect("preflight validates the ELF section-table offset"),
    ))
    .map_err(|_| {
        BackendError::InvalidArtifact("ELF section-table offset is not addressable".to_owned())
    })?;
    let offset = section_index
        .checked_mul(64)
        .and_then(|value| table_offset.checked_add(value))
        .and_then(|value| value.checked_add(field_offset))
        .ok_or_else(|| {
            BackendError::InvalidArtifact("ELF section-header field offset overflow".to_owned())
        })?;
    let end = offset.checked_add(field_size).ok_or_else(|| {
        BackendError::InvalidArtifact("ELF section-header field size overflow".to_owned())
    })?;
    if end > bytes.len() {
        return Err(BackendError::InvalidArtifact(
            "ELF section-header field is outside the object".to_owned(),
        ));
    }
    Ok(offset)
}

fn elf_section_header_u32(
    bytes: &[u8],
    section_index: usize,
    field_offset: usize,
) -> Result<u32, BackendError> {
    let offset = elf_section_header_field_offset(bytes, section_index, field_offset, 4)?;
    Ok(u32::from_le_bytes(
        bytes[offset..offset + 4]
            .try_into()
            .expect("section-header field bounds were checked"),
    ))
}

fn elf_section_header_u64(
    bytes: &[u8],
    section_index: usize,
    field_offset: usize,
) -> Result<u64, BackendError> {
    let offset = elf_section_header_field_offset(bytes, section_index, field_offset, 8)?;
    Ok(u64::from_le_bytes(
        bytes[offset..offset + 8]
            .try_into()
            .expect("section-header field bounds were checked"),
    ))
}

fn validate_elf_object(bytes: &[u8], expected_machine: u16) -> Result<(), BackendError> {
    preflight_elf_header(bytes)?;

    let actual_machine = u16::from_le_bytes([bytes[18], bytes[19]]);
    if actual_machine != expected_machine {
        return Err(BackendError::InvalidArtifact(format!(
            "ELF machine mismatch: expected {expected_machine}, got {actual_machine}"
        )));
    }

    use object::{
        Architecture, BinaryFormat, Object, ObjectKind, ObjectSection, ObjectSymbol,
        RelocationEncoding, RelocationFlags, RelocationKind, RelocationTarget, SymbolKind,
        SymbolScope, SymbolSection,
    };

    let file = object::File::parse(bytes).map_err(|error| {
        BackendError::InvalidArtifact(format!("ELF parser rejected object: {error}"))
    })?;
    if file.format() != BinaryFormat::Elf || file.kind() != ObjectKind::Relocatable {
        return Err(BackendError::InvalidArtifact(
            "parsed object is not a relocatable ELF file".to_owned(),
        ));
    }
    let expected_architecture = match expected_machine {
        62 => Architecture::X86_64,
        183 => Architecture::Aarch64,
        _ => {
            return Err(BackendError::InvalidArtifact(
                "unsupported ELF machine for admission".to_owned(),
            ));
        }
    };
    if file.architecture() != expected_architecture {
        return Err(BackendError::InvalidArtifact(
            "parsed ELF architecture does not match the expected machine".to_owned(),
        ));
    }

    let (expected_relocation_type, expected_encoding, expected_size, expected_addend) =
        match expected_machine {
            62 => (
                object::elf::RelocationType(4),
                RelocationEncoding::X86Branch,
                32_u8,
                -4_i64,
            ),
            183 => (
                object::elf::RelocationType(283),
                RelocationEncoding::AArch64Call,
                26_u8,
                0_i64,
            ),
            _ => unreachable!("supported machine checked above"),
        };

    let text_section = file.section_by_name(".text").ok_or_else(|| {
        BackendError::InvalidArtifact("ELF object is missing its .text section".to_owned())
    })?;
    if text_section.kind() != object::SectionKind::Text {
        return Err(BackendError::InvalidArtifact(
            "ELF .text section has an unexpected section kind".to_owned(),
        ));
    }
    let text_section_index = text_section.index();

    let mut section_count = 0_usize;
    let mut symbol_count = 0_usize;
    let mut relocation_count = 0_usize;
    let mut entry_symbol_count = 0_usize;
    let mut file_symbol_count = 0_usize;
    let mut text_section_count = 0_usize;
    let mut stack_note_count = 0_usize;
    let mut symtab_count = 0_usize;
    let mut strtab_count = 0_usize;
    let mut shstrtab_count = 0_usize;
    let mut rela_text_count = 0_usize;
    let mut seen_section_names = std::collections::HashSet::new();
    let mut section_indices = std::collections::HashMap::new();
    let mut seen_symbol_names = std::collections::HashSet::new();

    for section in file.sections() {
        section_count += 1;
        if section_count > MAX_ELF_SECTIONS || section.size() > MAX_ELF_OBJECT_SIZE as u64 {
            return Err(BackendError::InvalidArtifact(
                "ELF section count or section size exceeds the admission limit".to_owned(),
            ));
        }
        let section_name = section.name().map_err(|error| {
            BackendError::InvalidArtifact(format!("invalid ELF section name: {error}"))
        })?;
        if !seen_section_names.insert(section_name.to_owned()) {
            return Err(BackendError::InvalidArtifact(
                "ELF contains duplicate section names".to_owned(),
            ));
        }
        section_indices.insert(section_name.to_owned(), section.index().0);

        let (section_type, section_flags) = match section.flags() {
            object::SectionFlags::Elf {
                sh_type, sh_flags, ..
            } => (sh_type, sh_flags),
            _ => {
                return Err(BackendError::InvalidArtifact(
                    "ELF section flags are not in the expected ELF format".to_owned(),
                ));
            }
        };
        let expected_section = match section_name {
            ".text" => {
                text_section_count += 1;
                (
                    object::elf::SectionType(1),
                    object::elf::SHF_ALLOC | object::elf::SHF_EXECINSTR,
                )
            }
            ".note.GNU-stack" => {
                stack_note_count += 1;
                (object::elf::SectionType(1), object::elf::SectionFlags(0))
            }
            ".rela.text" => {
                rela_text_count += 1;
                (object::elf::SectionType(4), object::elf::SectionFlags(0x40))
            }
            ".symtab" => {
                symtab_count += 1;
                (object::elf::SectionType(2), object::elf::SectionFlags(0))
            }
            ".strtab" => {
                strtab_count += 1;
                (object::elf::SectionType(3), object::elf::SectionFlags(0))
            }
            ".shstrtab" => {
                shstrtab_count += 1;
                (object::elf::SectionType(3), object::elf::SectionFlags(0))
            }
            _ => {
                return Err(BackendError::InvalidArtifact(
                    "ELF section name is outside the native artifact allowlist".to_owned(),
                ));
            }
        };
        if section_type != expected_section.0 || section_flags != expected_section.1 {
            return Err(BackendError::InvalidArtifact(format!(
                "ELF section {section_name} has an unsupported type or flag combination"
            )));
        }
        if section_flags & object::elf::SHF_TLS != object::elf::SectionFlags(0) {
            return Err(BackendError::InvalidArtifact(
                "ELF thread-local storage sections are not admitted".to_owned(),
            ));
        }

        for (_, relocation) in section.relocations() {
            relocation_count += 1;
            if relocation_count > MAX_ELF_RELOCATIONS {
                return Err(BackendError::InvalidArtifact(
                    "ELF relocation count exceeds the admission limit".to_owned(),
                ));
            }
            if section_name != ".text" {
                return Err(BackendError::InvalidArtifact(
                    "relocations are only allowed in the .text section".to_owned(),
                ));
            }
            match relocation.flags() {
                RelocationFlags::Elf { r_type } if r_type == expected_relocation_type => {}
                _ => {
                    return Err(BackendError::InvalidArtifact(
                        "ELF relocation type is not in the architecture allowlist".to_owned(),
                    ));
                }
            }
            if relocation.kind() != RelocationKind::PltRelative
                || relocation.encoding() != expected_encoding
                || relocation.size() != expected_size
                || relocation.addend() != expected_addend
            {
                return Err(BackendError::InvalidArtifact(
                    "ELF call relocation does not match the supported ABI form".to_owned(),
                ));
            }

            let target_index = match relocation.target() {
                RelocationTarget::Symbol(index) => index,
                _ => {
                    return Err(BackendError::InvalidArtifact(
                        "ELF relocation target is not a symbol".to_owned(),
                    ));
                }
            };
            let target_symbol = file.symbol_by_index(target_index).map_err(|error| {
                BackendError::InvalidArtifact(format!(
                    "ELF relocation references an invalid symbol: {error}"
                ))
            })?;
            let target_name = target_symbol.name().map_err(|error| {
                BackendError::InvalidArtifact(format!(
                    "ELF relocation target has an invalid name: {error}"
                ))
            })?;
            let is_internal_function = target_name
                .strip_prefix("thangix_function_")
                .and_then(|suffix| suffix.parse::<u32>().ok())
                .is_some();
            if target_symbol.is_undefined()
                || target_symbol.kind() != SymbolKind::Text
                || target_symbol.scope() != SymbolScope::Compilation
                || target_symbol.section() != SymbolSection::Section(section.index())
                || !is_internal_function
                || target_symbol.is_weak()
            {
                return Err(BackendError::InvalidArtifact(
                    "ELF relocation must target a defined local Thangix function".to_owned(),
                ));
            }
        }
    }

    for symbol in file.symbols() {
        symbol_count += 1;
        if symbol_count > MAX_ELF_SYMBOLS {
            return Err(BackendError::InvalidArtifact(
                "ELF symbol count exceeds the admission limit".to_owned(),
            ));
        }
        if symbol.is_undefined() || symbol.is_weak() {
            return Err(BackendError::InvalidArtifact(
                "undefined or weak ELF symbols are not admitted".to_owned(),
            ));
        }
        let name = symbol.name().map_err(|error| {
            BackendError::InvalidArtifact(format!("invalid ELF symbol name: {error}"))
        })?;
        if !seen_symbol_names.insert(name.to_owned()) {
            return Err(BackendError::InvalidArtifact(
                "ELF contains duplicate symbol names".to_owned(),
            ));
        }

        match symbol.kind() {
            SymbolKind::File => {
                if name != "thangix_native_backend"
                    || symbol.scope() != SymbolScope::Compilation
                    || symbol.section() != SymbolSection::None
                {
                    return Err(BackendError::InvalidArtifact(
                        "ELF file symbol is outside the backend identity allowlist".to_owned(),
                    ));
                }
                file_symbol_count += 1;
            }
            SymbolKind::Text => {
                if !symbol.is_definition()
                    || symbol.size() == 0
                    || symbol.section() != SymbolSection::Section(text_section_index)
                {
                    return Err(BackendError::InvalidArtifact(
                        "ELF text symbol is not a definition in the .text section".to_owned(),
                    ));
                }
                match name {
                    ENTRY_SYMBOL if symbol.scope() == SymbolScope::Dynamic => {
                        entry_symbol_count += 1;
                    }
                    _ if symbol.scope() == SymbolScope::Compilation
                        && name
                            .strip_prefix("thangix_function_")
                            .and_then(|suffix| suffix.parse::<u32>().ok())
                            .is_some() => {}
                    _ => {
                        return Err(BackendError::InvalidArtifact(
                            "ELF text symbol is outside the Thangix function namespace".to_owned(),
                        ));
                    }
                }
            }
            _ => {
                return Err(BackendError::InvalidArtifact(
                    "ELF contains an unsupported symbol kind".to_owned(),
                ));
            }
        }
    }

    if entry_symbol_count != 1 || file_symbol_count != 1 {
        return Err(BackendError::InvalidArtifact(
            "ELF object must define one exported entry and one backend file symbol".to_owned(),
        ));
    }
    if text_section_count != 1
        || stack_note_count != 1
        || symtab_count != 1
        || strtab_count != 1
        || shstrtab_count != 1
        || rela_text_count > 1
    {
        return Err(BackendError::InvalidArtifact(
            "ELF section inventory does not match the native artifact contract".to_owned(),
        ));
    }

    let section_index = |name: &str| {
        section_indices.get(name).copied().ok_or_else(|| {
            BackendError::InvalidArtifact(format!("ELF object is missing its {name} section"))
        })
    };
    let symtab_index = section_index(".symtab")?;
    let strtab_index = section_index(".strtab")?;
    let text_index = section_index(".text")?;
    let local_symbol_count = file
        .symbols()
        .filter(|symbol| symbol.scope() == SymbolScope::Compilation)
        .count();
    let first_global_symbol = u32::try_from(local_symbol_count + 1).map_err(|_| {
        BackendError::InvalidArtifact(
            "ELF local symbol count exceeds the supported range".to_owned(),
        )
    })?;

    if elf_section_header_u32(bytes, symtab_index, 40)? != strtab_index as u32
        || elf_section_header_u32(bytes, symtab_index, 44)? != first_global_symbol
        || elf_section_header_u64(bytes, symtab_index, 48)? != 8
        || elf_section_header_u64(bytes, symtab_index, 56)? != 24
    {
        return Err(BackendError::InvalidArtifact(
            "ELF symbol table has invalid string-table linkage or entry metadata".to_owned(),
        ));
    }

    if let Some(&rela_index) = section_indices.get(".rela.text") {
        if elf_section_header_u32(bytes, rela_index, 40)? != symtab_index as u32
            || elf_section_header_u32(bytes, rela_index, 44)? != text_index as u32
            || elf_section_header_u64(bytes, rela_index, 48)? != 8
            || elf_section_header_u64(bytes, rela_index, 56)? != 24
        {
            return Err(BackendError::InvalidArtifact(
                "ELF relocation section has invalid symbol-table linkage or entry metadata"
                    .to_owned(),
            ));
        }
    }

    Ok(())
}

#[cfg(test)]
#[path = "elf_admission_tests.rs"]
mod elf_admission_tests;
