# NB-3 Cranelift Backend Spike v1

Status: **Research spike / implementation gate — not selected for production**

Parent: PR #93 (THXB v1 to verified IR builder)

## Executive result

Cranelift is the leading candidate for a small relocatable-object backend, but this research does **not** yet approve adding it to `thangix-core` or selecting a production dependency version.

The official Wasmtime/Cranelift documentation identifies:
- `cranelift-codegen` as the low-level machine-code generator.
- `cranelift-module` as the module abstraction.
- `cranelift-object` as the object-file backend.
- `ObjectModule` as the object-emission implementation, distinct from `JITModule`.

This matches Thangix's offline-object requirement and avoids JIT as a dependency of the initial execution model.

References:
- https://github.com/bytecodealliance/wasmtime/blob/main/cranelift/docs/index.md
- https://github.com/bytecodealliance/wasmtime/blob/main/cranelift/module/README.md
- https://github.com/bytecodealliance/wasmtime/blob/main/cranelift/object/README.md

## Compatibility finding: MSRV

The existing `native/thangix-core/Cargo.toml` declares Rust 1.74. Current Cranelift release lines have moved substantially beyond that baseline. The isolated prototype pins Cranelift 0.138.1; its `cranelift-codegen` manifest declares edition 2024 and Rust 1.97.0.

References:
- https://docs.rs/crate/cranelift-codegen/0.138.1/source/Cargo.toml
- https://docs.rs/crate/cranelift-object/0.136.1/source/Cargo.toml (prior release line)

Therefore:
1. Do not add current Cranelift crates directly to `thangix-core`.
2. Do not silently raise the core crate's MSRV.
3. Keep the spike in `native/backend-spike`, with a separate Rust 1.97 requirement and exact Cranelift 0.138.1 direct dependency pins. Its committed `Cargo.lock` fixes the complete resolved dependency graph, including compatible transitive patch releases; CI must use `--locked`.
4. Before production adoption, compare an older Cranelift line compatible with the existing MSRV against the maintenance and security cost of raising MSRV in a separately approved change.

## Cross-target requirement

The user's available development device is Android/Termux on AArch64. The first output target remains `x86_64-unknown-linux-gnu`.

The build host and object target must be independent:
- Build host: AArch64 Linux/Android environment.
- Requested object target: x86-64 Linux ELF.
- Expected artifact: relocatable ELF object, not an executable and not a loaded library.

A successful x86-64 CI build on an x86-64 runner is insufficient evidence for this requirement. The spike includes an AArch64-hosted job that emits an x86-64 ELF object and inspects its ELF machine field. This validates architecture-independent target selection on AArch64 Linux, but it does **not** prove Android/Termux compatibility. A separate Termux-device build remains required before claiming that support.

## Candidate comparison

| Criterion | Cranelift | LLVM / Inkwell |
|---|---|---|
| Native object emission | Dedicated `cranelift-object` backend | LLVM target-machine object emission |
| Integration surface | Rust crates and module API | LLVM toolchain plus Rust bindings |
| Toolchain footprint | Expected smaller; must measure actual build | Larger external toolchain footprint |
| Cross-target validation | Must prove explicit target ISA works on AArch64 host | Mature target support, but LLVM installation/target components must be validated |
| Current decision | First candidate for isolated spike | Retained alternative |

This is a qualitative comparison, not a benchmark. No performance or binary-size advantage is claimed.

## Required executable spike

The implementation must remain isolated from `thangix-core` and must not be linked into the runtime.

Minimum prototype:
1. Construct a Cranelift object module for the explicit target triple `x86_64-unknown-linux-gnu`.
2. Define one exported function with a deterministic integer result.
3. Emit relocatable object bytes to a file.
4. Inspect the artifact and assert ELF format and x86-64 machine architecture.
5. Run the same test from an AArch64 Linux CI runner.
6. Keep the AArch64 host test separate from the Android/Termux device acceptance test.
7. Record compiler version, Cranelift crate versions, build duration, artifact size, and target metadata.

Do not execute generated machine code in this spike. Do not add JIT, executable memory, linking into the Python runtime, or a default backend switch.

## Acceptance gates

- [ ] Cranelift dependency line selected with an explicit MSRV decision.
- [x] Isolated spike crate builds with a committed lockfile and `--locked` CI commands.
- [x] x86-64 Linux host emits a valid x86-64 ELF relocatable object.
- [x] AArch64 Linux host emits the same target architecture object.
- [ ] Termux/AArch64 device build is tested before Android/Termux support is claimed.
- [x] Object metadata is checked; generated code is not executed.
- [x] Existing Native Core remains buildable at Rust 1.74; no MSRV change was made.
- [x] No runtime, CLI, Python fallback, Type System, or public language semantics change.

## Decision

**Cranelift remains the preferred candidate, not yet the selected production backend.** The isolated object-emission prototype demonstrates that both x86-64 Linux and AArch64 Linux build hosts can produce the requested x86-64 ELF relocatable object. If the Rust-version or Termux constraints cannot be met without destabilizing the core, retain the backend abstraction and reassess LLVM or a later Cranelift release line.

## Prototype status

An isolated executable prototype exists at `native/backend-spike`. It emits a deterministic exported function returning 42 and validates ELF64, little-endian encoding, relocatable object type, and x86-64 machine ID from the object header. The CI workflow runs this on x86-64 Linux and AArch64 Linux hosts, then independently checks the artifact with `readelf`.

The committed lockfile was recovered from the successful CI artifact and compared byte-for-byte between the two host jobs. Both copies were identical (SHA-256: `9db0c48c273ac7673620677da7012745feb341b1652833bb784812b117c795e1`). The workflow no longer regenerates dependencies; it uses `cargo test --locked` and `cargo run --locked`.

Android/Termux remains untested. NB-3 is not complete until a separate Termux device acceptance test is completed and the remaining production dependency/MSRV decision is made.
