# Native backend spike: Cranelift x86-64 ELF

This crate is an isolated feasibility probe. It is deliberately not a dependency of `thangix-core` and does not consume or change the production IR pipeline.

## What it proves

- Select the `x86_64-unknown-linux-gnu` target ISA dynamically.
- Build a small Cranelift function that computes an integer result.
- Emit a relocatable object with `cranelift-object::ObjectModule`.
- Validate the ELF magic, ELF64 little-endian class, `ET_REL` file type, and `EM_X86_64` machine field.
- Run the same probe on x86-64 Linux and AArch64 Linux CI hosts.

The AArch64 Linux job proves host/target separation on Linux. It does **not** prove that Cranelift can be built on Android/Termux.

## Toolchain and dependency gate

The probe pins the Cranelift crates to 0.138.1. That release declares Rust 1.97 as its minimum version. The main `thangix-core` crate currently declares Rust 1.74; this experiment does not change that MSRV.

A Rust compiler issue documents a SIGSEGV while compiling Cranelift 0.118.0 on Android/Termux AArch64 with rustc 1.85.1. The issue is still open in the source checked for this spike. This is a known risk signal, not proof that 0.138.1 has the same failure. A real Termux build using the pinned toolchain is still required before Cranelift can be approved for the production dependency graph.

## Pass criteria

1. Both Linux host jobs compile and pass the object-header tests.
2. Both jobs emit an x86-64 ELF relocatable object and `readelf` identifies it as `REL` / `X86-64`.
3. Android/Termux AArch64 can build and run the isolated probe with the chosen Rust toolchain, or a documented alternative build-host workflow is accepted.
4. The project explicitly accepts the Cranelift MSRV increase for the isolated backend crate or selects a compatible pinned release.

Until all gates pass, Cranelift remains a candidate only. No backend dependency is added to `thangix-core`, no machine code is emitted by the language compiler, and no runtime selection changes.

## References

- [Cranelift ISA selection and dynamic target support](https://docs.rs/cranelift-codegen/latest/cranelift_codegen/isa/index.html)
- [Cranelift ObjectModule emits native object files](https://github.com/bytecodealliance/wasmtime/blob/main/cranelift/module/README.md)
- [Cranelift 0.138.1 manifest and Rust 1.97 MSRV](https://docs.rs/crate/cranelift-codegen/0.138.1/source/Cargo.toml)
- [Rust issue #138889: Cranelift compilation crash on Termux](https://github.com/rust-lang/rust/issues/138889)
