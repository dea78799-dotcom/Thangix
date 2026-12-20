# Thangix Native Core

This crate is the first isolated Rust component in the Thangix runtime architecture.
It currently provides:

- A dependency-free Rust library (rlib) and native library (cdylib/staticlib).
- A stable ABI version query.
- Bounded THXR v1 header validation with deterministic status codes.
- A dependency-free typed SSA-style native IR model with block-local values, explicit control-flow arguments, deterministic formatting, and a verifier.
- A bounded THXB v1 to IR builder for integer/boolean arithmetic, comparisons, equality, boolean negation, and conditional control flow with verified stack merges.
- Unit tests for the golden THXR framing vector and malformed headers.

## Current boundary

The IR module is an internal compiler representation, not a user-facing type system or serialized bytecode format. Its verifier checks value definitions and types, checked integer operations, block parameters, control-flow targets, terminators, return types, resource bounds, and reachability. The THXB v1 builder converts the currently representable integer/boolean subset, including short-circuit branch structure, and verifies the resulting IR before returning it. Local-variable operations and integer division/remainder are rejected explicitly until the IR model supports them. Backend libraries must only receive verified IR.

The validator checks the 20-byte THXR v1 header, format version, nonzero schema
identity, field-count bounds, payload length, and the 1 MiB record limit. It does
**not** decode fields or prove that payload bytes conform to a registered schema.

The C ABI accepts a borrowed pointer and length. The caller must provide a readable
buffer for the duration of the call. The library does not retain the pointer, allocate
from caller-controlled sizes, load shared libraries, or expose native pointers to
Thangix source programs.

## Verify

From this directory:

    cargo fmt --check
    cargo test --locked
    cargo clippy --all-targets --all-features -- -D warnings

No performance improvement is claimed yet. This crate is an interoperability
foundation, not a replacement for the Python tree-walk interpreter.
