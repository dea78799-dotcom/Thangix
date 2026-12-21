# Native Backend Adapter Integration v1

Status: **Opt-in source-to-object CLI slice implemented; production runtime loading remains out of scope**
Base: PR #139, stacked on PR #128.
Purpose: move the verified-IR Cranelift work from an isolated spike toward a reusable backend crate without coupling the stable runtime core to a code-generator dependency.

## 1. Current verified foundation

The current branch contains:

- `native/thangix-core`: dependency-free Rust core, declared Rust 1.74 MSRV.
- `ir::Module::verify()`: verifies functions, typed values, control-flow edges, direct-call signatures, and rejects recursive call cycles.
- `ir_builder`: converts bounded THXB v1 programs into verified typed IR.
- `native/backend-spike`: Cranelift 0.138.1 object emission and executable differential tests on x86-64 and AArch64 Linux.
- CI evidence on PR #139: 63 AArch64 tests and 61 x86-64 tests passed; cross-host artifact comparison passed.

The spike is not a runtime backend. It is not a dependency of `thangix-core`, does not load generated code in the Thangix runtime, and does not provide a production executable-code loader.

## 2. Architectural decision

Create a separate crate at `native/cranelift-backend` that depends on `thangix-core` and owns all Cranelift dependencies.

Do **not** add Cranelift to `native/thangix-core/Cargo.toml`.

Reasons:

1. `thangix-core` currently declares Rust 1.74 and has no third-party dependencies. Cranelift 0.138.1 currently requires a newer toolchain (the spike uses Rust 1.97).
2. The verified IR and THXB contracts should remain usable by the VM, Python FFI, tests, and future backends without pulling in Cranelift.
3. The backend adapter is an implementation detail. No Cranelift type may cross the public Thangix backend boundary.
4. A separate crate makes dependency size, toolchain requirements, and target support explicit.

Dependency direction:

```text
Python frontend
    |
    | THXB v1 bytes
    v
thangix-core (Rust 1.74, dependency-free)
    | decode + verify + THXB-to-IR
    | public verified IR types
    v
cranelift-backend (separate crate, newer Rust toolchain)
    | target validation + lowering + object emission
    v
ObjectArtifact (owned bytes + target metadata)
```

The existing VM remains the default execution path and semantic reference. Native object generation is an explicit opt-in build command; it does not change runtime dispatch.

## 3. Public adapter contract

`native/cranelift-backend` currently exposes:

- `emit_object(&ir::Module, target_triple)`: verifies the complete core module, accepts x86-64/AArch64 Linux ELF targets, lowers it, and returns an owned object artifact.
- `emit_bytecode_object(thxb_bytes, target_triple)`: strictly decodes THXB v1, builds verified IR with `thangix-core::ir_builder`, wraps it as a core module, and delegates to `emit_object`.
- `ObjectArtifact`: owns bytes and target-triple metadata; callers cannot mutate the backend's internal state.
- `BackendError`: distinguishes invalid core IR, THXB decode failures, valid-but-unsupported bytecode/IR construction failures, unsupported targets, backend failures, and invalid emitted ELF.
- `ENTRY_SYMBOL`: the stable object entry symbol `thangix_entry`; additional functions use local `thangix_function_N` symbols.
- `thangix-native`: a bounded stdin-to-ELF CLI that validates THXB through the adapter, emits a `.thxm` sidecar, round-trips and validates that manifest against the object before writing, and atomically replaces each output file.

Cranelift types remain private. The adapter does not load objects, allocate executable memory, or expose generated function pointers. The entry symbol is an object-level ABI contract for the current harness, not yet a public application ABI.

## 4. Implemented adapter slice

The following work is now present in `native/cranelift-backend`:

1. The adapter consumes `thangix_core::ir::Module` directly; it does not compile duplicate IR or VM source files.
2. The core verifier runs at the public `emit_object` boundary before Cranelift lowering.
3. The backend emits relocatable ELF objects for x86-64 and AArch64 and validates ELF class, endianness, relocatable type, and machine architecture.
4. The exported entry symbol is `thangix_entry`; internal functions use local `thangix_function_N` symbols.
5. Host-native integration tests link emitted objects with a temporary C harness and execute them at `-O0` and `-O2`.
6. The harness compares checked-add results and overflow behavior with `thangix_core::vm::execute_module`, checks null output-pointer status, and protects the output slot with guard fields and ABI-width/offset assertions.
7. `emit_bytecode_object` connects the existing THXB v1 decoder and IR builder to the Cranelift object backend without introducing another compiler crate or adding Cranelift to core.
8. End-to-end tests compile THXB arithmetic and conditional-control-flow programs into native objects, execute them at `-O0` and `-O2`, and compare results with the core VM.
9. Invalid THXB input is rejected before code generation.
10. `thangix-native` accepts THXB from stdin, enforces the core bytecode size limit, creates a deterministic `.thxm` sidecar beside the requested object, decodes and validates the manifest against the emitted ELF object before writing, and writes both files through same-directory temporary files followed by rename; invalid input leaves existing outputs untouched.
11. The Python CLI adds opt-in `--emit-native --output ... --target ...`. Its conservative source bridge accepts top-level `let`, assignment, integer/boolean expression statements, `if/else`, and `while`. It uses typed local slots, emits `LOAD_LOCAL`/`STORE_LOCAL`/`POP` and explicit jump targets, and streams THXB to `thangix-native`.
12. The core IR builder carries mutable local state across control-flow edges using typed SSA block parameters. Definite-assignment analysis rejects reads that are uninitialized on any incoming path; conflicting local types at a merge are rejected. Local-state storage is bounded by the IR value budget.
13. Unsupported source remains on the normal interpreter path; native compilation never silently approximates unsupported syntax.
14. CI runs the adapter contract on native x86-64 and AArch64 Linux runners and separately confirms that the core remains independently buildable with no third-party dependencies.

Do not copy the entire VM into the backend crate. Do not make the backend depend on private source paths from the spike.

## 5. Correctness and security gates

The adapter is not ready for runtime use until all of these are true:

- The core verifier runs before backend lowering.
- Invalid modules are rejected without invoking Cranelift lowering.
- Unsupported target triples and unsupported object formats return explicit errors.
- All current IR instructions and CFG forms are either supported or rejected explicitly; no silent instruction omission.
- THXB bytecode must pass strict decoding and IR construction before object emission.
- Checked add/subtract/multiply/negate preserve Thangix overflow status semantics.
- Direct calls preserve argument/result types and propagate callee status.
- Unit results do not write a fabricated value to the output slot.
- Null output pointers are rejected before generated IR executes.
- The C harness checks output-slot guard values and ABI widths/alignment.
- Both optimization levels `-O0` and `-O2` match the VM for checked arithmetic success and overflow on x86-64 and AArch64.
- The C harness checks null output pointers, output-slot guard values, status/value widths, and output layout.
- Exact-head CI must pass locked adapter tests, locked core tests, formatting, and Clippy with warnings denied.
- No generated code is loaded by the production runtime in this milestone.

## 6. Explicit non-goals

This adapter milestone does not include:

- JIT compilation or executable-memory allocation.
- Dynamic library loading or symbol resolution in the production runtime.
- A public C ABI for generated functions.
- Python runtime auto-selection or default backend switching. Native compilation is explicit and opt-in.
- Fallback after partially executing side-effecting programs.
- Android/Termux support claims.
- Performance claims based only on object-emission tests.

## 6.1 Native artifact manifest

The Cranelift adapter now emits a versioned THXM v2 manifest for generated objects and retains v1 decoding compatibility. It records the ABI version, target triple, ELF format, entry symbol, object length, CRC32, and SHA-256; the binary encoding is deterministic and rejects malformed or trailing data.

The CLI writes the manifest to the requested object's path with the extension replaced by `.thxm` (for example, `program.o` produces `program.thxm`). The manifest is encoded, decoded, and validated against the generated object before either output is written. The checksum is for accidental-corruption detection only. It is not cryptographic integrity or producer authentication. New CLI outputs use THXM v2 with CRC32 and SHA-256, while the decoder retains v1 compatibility. See [Native Artifact Manifest v2](NATIVE_ARTIFACT_MANIFEST_V2.md) for the wire format and trust boundary. This metadata validator does not load or execute objects.

## 7. Follow-on runtime integration gate

The initial generated-object invocation convention is documented as a design proposal in [Native Invocation ABI v1](NATIVE_INVOCATION_ABI_V1.md). It records the currently tested entry signature and status mapping, separates implemented object ownership from the unimplemented runtime loader lifecycle, and lists the acceptance gates for any future runtime integration.

That document is not a production runtime contract. The loader, relocation policy, executable-memory permissions, in-flight call tracking, unload safety, native resource limits, cancellation, and safe fallback boundary remain unimplemented.

Until those gates are reviewed, implemented, and validated on both supported architectures, the supported production execution path remains the existing VM/Python runtime.

## 8. THXB-to-native compilation path

The adapter now also exposes `emit_bytecode_object(&[u8], target_triple)`. This is the first integrated compiler path from the existing serialized bytecode frontend contract:

1. `decode_program` validates THXB v1 framing, opcodes, operands, and control-flow targets.
2. `ir_builder::build_ir` converts the decoded program into typed, verified CFG IR.
3. The adapter wraps that function in a core IR module and calls the same `emit_object` verification/lowering path.
4. The caller receives an owned relocatable ELF artifact or a typed error. No generated code is loaded or executed by the library.

The integration tests exercise arithmetic and both conditional branch outcomes. Native results are checked against the core VM at `-O0` and `-O2` on each supported host architecture.

The current end-user build route is now connected:

```sh
cargo build --release --manifest-path native/cranelift-backend/Cargo.toml --bin thangix-native
export PATH="$PWD/native/cranelift-backend/target/release:$PATH"
thangix program.thx --emit-native --output program.o --target x86_64-unknown-linux-gnu
```

The Python CLI compiles supported top-level `let` declarations, assignments, and integer/boolean expressions into THXB, passes the bytes to `thangix-native` over stdin, and reports the resulting object path. Local variables are statically constrained to their initially inferred `int` or `bool` type. The core builder converts local stores and loads into SSA values, including block parameters for branch and loop-carried values. A read before initialization on any incoming path is rejected. Expression statements before the final statement are discarded; a final expression supplies the object entry result. The Python source bridge now lowers structured `if/else` and `while` statements, including mutable-local assignments across branch merges and loop backedges. It also permits short-circuit boolean expressions when locals are declared. Local declarations inside control-flow blocks remain unsupported; locals must be declared at top level. `for`, `break`, `continue`, function calls, dynamic type changes, and other unsupported syntax remain interpreter-only. Set `THANGIX_NATIVE_COMPILER` if the executable is installed under a different path. It does not prove general Thangix frontend coverage or production runtime dispatch.

## 9. Acceptance evidence

Validated implementation commit `a7469e8f5f8567aae0d4fe49b2f17950877f7bed`:

- Rust core workflow run `50729041158` passed: 53 unit tests, Rust formatting, Clippy with warnings denied, and release build.
- Python workflow run `50729041037` passed on Python 3.10 Ubuntu, Python 3.12 Ubuntu, and Python 3.12 Windows; each matrix job ran 282 tests.
- Native adapter PR workflow run `50729041063` and push workflow run `50729034700` both passed on x86-64 and AArch64.
- Each native architecture passed 9 adapter contract tests, 5 native CLI integration tests, 53 core tests, Rust formatting, Clippy with warnings denied, and dependency isolation.
- The Python-source-to-native-object integration test passed on both architectures, including mutable-local source compilation through THXB to a validated ELF object.
- CFG regression coverage includes branch merges, loop-carried locals, definite-assignment rejection, and bounded local-state storage.
- Native generation remains opt-in. The VM remains the default production execution path.

The default runtime remains unchanged: the adapter is not wired into production execution and the VM remains the supported path.

The next milestone is expanding the Python source bridge to structured control flow and function boundaries, then designing a safe, versioned invocation boundary. Object emission and test-harness execution alone do not authorize loading arbitrary generated code in the production runtime.
