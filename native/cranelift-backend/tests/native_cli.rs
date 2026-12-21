use std::fs;
use std::io::Write;
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};

use thangix_cranelift_backend::{AbiVersion, ArtifactManifest};

static NEXT_ID: AtomicU64 = AtomicU64::new(0);

struct TestDirectory(std::path::PathBuf);

impl TestDirectory {
    fn new() -> Self {
        let id = NEXT_ID.fetch_add(1, Ordering::Relaxed);
        let path =
            std::env::temp_dir().join(format!("thangix-native-cli-{}-{id}", std::process::id()));
        fs::create_dir(&path).expect("create isolated CLI test directory");
        Self(path)
    }
}

impl Drop for TestDirectory {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn run_cli(input: &[u8], output: &std::path::Path, target: &str) -> std::process::Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_thangix-native"))
        .args([
            "--output",
            output.to_str().expect("UTF-8 test path"),
            "--target",
            target,
        ])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("start native compiler CLI");
    child
        .stdin
        .take()
        .expect("stdin pipe")
        .write_all(input)
        .expect("write THXB input");
    child
        .wait_with_output()
        .expect("wait for native compiler CLI")
}

fn valid_program() -> Vec<u8> {
    let mut bytes = Vec::from(*thangix_core::bytecode::MAGIC);
    bytes.extend_from_slice(&thangix_core::bytecode::FORMAT_MAJOR.to_le_bytes());
    bytes.extend_from_slice(&thangix_core::bytecode::FORMAT_MINOR.to_le_bytes());
    bytes.extend_from_slice(&2_u32.to_le_bytes());
    bytes.extend_from_slice(&0_u32.to_le_bytes());
    bytes.push(thangix_core::vm::Opcode::ConstInt as u8);
    bytes.extend_from_slice(&42_i64.to_le_bytes());
    bytes.push(thangix_core::vm::Opcode::Halt as u8);
    bytes.extend_from_slice(&0_i64.to_le_bytes());
    bytes
}

#[test]
fn python_source_cli_builds_a_native_object_end_to_end() {
    let directory = TestDirectory::new();
    let source_path = directory.0.join("answer.thx");
    let output_path = directory.0.join("answer.o");
    let manifest_path = output_path.with_extension("thxm");
    fs::write(
        &source_path,
        "let total = 0\nwhile total < 3 {\ntotal = total + 1\n}\nif total == 3 {\ntotal = total + 2\n} else {\ntotal = 0\n}\ntotal * 1\n",
    )
    .expect("write Thangix source");

    let repository_root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let result = Command::new("python3")
        .arg("-c")
        .arg("import sys; from thangix.cli import main; raise SystemExit(main(sys.argv[1:]))")
        .arg(&source_path)
        .args([
            "--emit-native",
            "--output",
            output_path.to_str().expect("UTF-8 output path"),
            "--target",
            "x86_64-unknown-linux-gnu",
        ])
        .current_dir(repository_root)
        .env(
            "THANGIX_NATIVE_COMPILER",
            env!("CARGO_BIN_EXE_thangix-native"),
        )
        .output()
        .expect("run Python source-to-native CLI");

    assert!(
        result.status.success(),
        "Python-to-native pipeline failed: {}",
        String::from_utf8_lossy(&result.stderr)
    );
    let object = fs::read(output_path).expect("Python CLI emitted native object");
    assert_eq!(&object[..4], b"\x7fELF");
    assert_eq!(u16::from_le_bytes([object[18], object[19]]), 62);
    let manifest = ArtifactManifest::from_bytes(
        &fs::read(manifest_path).expect("Python CLI emits artifact manifest"),
    )
    .expect("Python CLI manifest is valid");
    manifest
        .validate_bytes(
            "x86_64-unknown-linux-gnu",
            &object,
            AbiVersion::new(1, 0),
        )
        .expect("Python CLI manifest validates emitted object");
}

#[test]
fn cli_emits_x86_64_elf_from_stdin_bytecode() {
    let directory = TestDirectory::new();
    let output_path = directory.0.join("program.o");
    let manifest_path = output_path.with_extension("thxm");
    let result = run_cli(&valid_program(), &output_path, "x86_64-unknown-linux-gnu");

    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    let object = fs::read(output_path).expect("native object is written");
    assert_eq!(&object[..4], b"\x7fELF");
    assert_eq!(u16::from_le_bytes([object[18], object[19]]), 62);
    let manifest = ArtifactManifest::from_bytes(
        &fs::read(manifest_path).expect("CLI emits artifact manifest"),
    )
    .expect("CLI manifest is valid");
    manifest
        .validate_bytes(
            "x86_64-unknown-linux-gnu",
            &object,
            AbiVersion::new(1, 0),
        )
        .expect("manifest validates emitted object");
}

#[test]
fn cli_rejects_invalid_bytecode_without_creating_output() {
    let directory = TestDirectory::new();
    let output_path = directory.0.join("invalid.o");
    let result = run_cli(b"not THXB", &output_path, "x86_64-unknown-linux-gnu");

    assert_eq!(result.status.code(), Some(2));
    assert!(String::from_utf8_lossy(&result.stderr).contains("native compilation failed"));
    assert!(!output_path.exists());
    assert!(!output_path.with_extension("thxm").exists());
}

#[test]
fn cli_rejects_unsupported_targets_without_creating_output() {
    let directory = TestDirectory::new();
    let output_path = directory.0.join("unsupported.o");
    let result = run_cli(&valid_program(), &output_path, "wasm32-unknown-unknown");

    assert_eq!(result.status.code(), Some(2));
    assert!(!output_path.exists());
    assert!(!output_path.with_extension("thxm").exists());
}

#[test]
fn cli_replaces_existing_output_only_after_successful_compilation() {
    let directory = TestDirectory::new();
    let output_path = directory.0.join("program.o");
    let manifest_path = output_path.with_extension("thxm");
    fs::write(&output_path, b"previous artifact").expect("seed previous output");
    fs::write(&manifest_path, b"previous manifest").expect("seed previous manifest");

    let failed = run_cli(b"invalid", &output_path, "x86_64-unknown-linux-gnu");
    assert_eq!(failed.status.code(), Some(2));
    assert_eq!(
        fs::read(&output_path).expect("previous output remains"),
        b"previous artifact"
    );
    assert_eq!(
        fs::read(&manifest_path).expect("previous manifest remains"),
        b"previous manifest"
    );

    let succeeded = run_cli(&valid_program(), &output_path, "x86_64-unknown-linux-gnu");
    assert!(succeeded.status.success());
    let object = fs::read(output_path).expect("new object written");
    assert_eq!(&object[..4], b"\x7fELF");
    let manifest = ArtifactManifest::from_bytes(
        &fs::read(manifest_path).expect("new manifest written"),
    )
    .expect("new manifest is valid");
    manifest
        .validate_bytes(
            "x86_64-unknown-linux-gnu",
            &object,
            AbiVersion::new(1, 0),
        )
        .expect("new manifest validates new object");
}
