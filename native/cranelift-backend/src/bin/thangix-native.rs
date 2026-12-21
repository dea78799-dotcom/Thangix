use std::env;
use std::fs::{self, OpenOptions};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use thangix_core::bytecode::MAX_BYTECODE_BYTES;
use thangix_cranelift_backend::{AbiVersion, ArtifactManifest, emit_bytecode_object};

fn usage() -> &'static str {
    "Usage: thangix-native --output <object.o> [--target <triple>]\n\
     Reads one bounded THXB v1 program from stdin and writes a relocatable ELF object.\n\
     Supported targets: x86_64-unknown-linux-gnu, aarch64-unknown-linux-gnu"
}

fn parse_args() -> Result<(PathBuf, String), String> {
    let mut args = env::args_os().skip(1);
    let mut output = None;
    let mut target = "x86_64-unknown-linux-gnu".to_owned();

    while let Some(argument) = args.next() {
        match argument.to_str() {
            Some("--help" | "-h") => {
                println!("{}", usage());
                return Err(String::new());
            }
            Some("--output" | "-o") => {
                let value = args.next().ok_or("--output requires a path")?;
                output = Some(PathBuf::from(value));
            }
            Some("--target") => {
                let value = args.next().ok_or("--target requires a triple")?;
                target = value
                    .into_string()
                    .map_err(|_| "target triple must be valid UTF-8")?;
            }
            _ => return Err(format!("unknown argument: {}", argument.to_string_lossy())),
        }
    }

    let output = output.ok_or("--output is required")?;
    if output.as_os_str().is_empty() {
        return Err("--output must not be empty".to_owned());
    }
    Ok((output, target))
}

fn write_artifact_atomically(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let file_name = path
        .file_name()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "output needs a file name"))?;
    let temporary_name = format!(
        ".{}.thangix-{}.tmp",
        file_name.to_string_lossy(),
        std::process::id()
    );
    let temporary_path = path.with_file_name(temporary_name);

    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&temporary_path)?;
    let write_result = (|| {
        file.write_all(bytes)?;
        file.sync_all()?;
        drop(file);
        fs::rename(&temporary_path, path)
    })();

    if write_result.is_err() {
        let _ = fs::remove_file(&temporary_path);
    }
    write_result
}

fn run() -> Result<(), String> {
    let (output, target) = parse_args()?;
    let mut bytecode = Vec::new();
    io::stdin()
        .take((MAX_BYTECODE_BYTES + 1) as u64)
        .read_to_end(&mut bytecode)
        .map_err(|error| format!("unable to read THXB input: {error}"))?;
    if bytecode.len() > MAX_BYTECODE_BYTES {
        return Err(format!(
            "THXB input exceeds the {MAX_BYTECODE_BYTES}-byte limit"
        ));
    }

    let artifact = emit_bytecode_object(&bytecode, &target)
        .map_err(|error| format!("native compilation failed: {error}"))?;
    let manifest_path = output.with_extension("thxm");
    if manifest_path == output {
        return Err("object output path conflicts with the .thxm manifest path".to_owned());
    }
    let manifest = ArtifactManifest::new(&artifact, AbiVersion::new(1, 0));
    let manifest_bytes = manifest
        .to_bytes()
        .map_err(|error| format!("unable to encode artifact manifest: {error}"))?;
    let decoded_manifest = ArtifactManifest::from_bytes(&manifest_bytes)
        .map_err(|error| format!("unable to validate encoded artifact manifest: {error}"))?;
    decoded_manifest
        .validate_artifact(&artifact, AbiVersion::new(1, 0))
        .map_err(|error| format!("artifact manifest validation failed: {error}"))?;
    write_artifact_atomically(&output, artifact.bytes())
        .map_err(|error| format!("unable to write native object: {error}"))?;
    write_artifact_atomically(&manifest_path, &manifest_bytes)
        .map_err(|error| format!("unable to write artifact manifest: {error}"))?;
    eprintln!(
        "wrote {} bytes for {} to {} with manifest {}",
        artifact.bytes().len(),
        artifact.target_triple(),
        output.display(),
        manifest_path.display()
    );
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) if error.is_empty() => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}\n\n{}", usage());
            ExitCode::from(2)
        }
    }
}
