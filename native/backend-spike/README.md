# Thangix Cranelift backend spike

This crate is an isolated experiment. It is not a dependency of `thangix-core` and is not used by the Python runtime.

## Purpose

Build a Cranelift `ObjectModule` for the explicit target `x86_64-unknown-linux-gnu`, emit a relocatable object, then independently inspect its ELF format, machine architecture, object kind, and exported probe symbol.

The probe function returns the constant integer 42. The generated machine code is never executed.

## Toolchain boundary

- Existing `thangix-core` remains on Rust 1.74.
- This isolated spike uses Cranelift 0.138.1 and Rust 1.97.
- Direct Cranelift dependencies are exact-version pinned.
- CI generates and uses a lockfile during each run and uploads it with the object artifact. The lockfile is not yet committed; dependency graph reproducibility is therefore a remaining acceptance item.

## Cross-target evidence

The workflow runs on x86-64 Linux and AArch64 Linux hosts. Both hosts must emit an x86-64 Linux ELF relocatable object.

An AArch64 Linux CI pass is not proof of Android/Termux support. A separate on-device Termux/AArch64 build remains required before that platform is claimed.

## Non-goals

No JIT, executable-memory allocation, machine-code execution, runtime integration, Python fallback changes, default backend switch, or public language semantic changes.
