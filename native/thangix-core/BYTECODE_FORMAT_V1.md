# THXB Bytecode Envelope v1

THXB is the binary transport format between the Thangix frontend and native Rust VM.
The Python encoder emits bytes; the Rust decoder independently validates the entire
record before constructing instructions.

## Header

All integers are little-endian. The fixed header is 16 bytes:

| Offset | Width | Field | Value |
|---:|---:|---|---|
| 0 | 4 | Magic | ASCII THXB |
| 4 | 2 | Major | 1 |
| 6 | 2 | Minor | 0 |
| 8 | 4 | Instruction count | 1..1,000,000 |
| 12 | 4 | Local count | 0..100,000 |

## Instruction records

Each instruction is 9 bytes: one opcode byte and one signed i64 operand. Opcode values
match the stable discriminants in src/vm.rs. Operand-free instructions require zero.
Boolean operands are 0 or 1. Jump targets are absolute instruction indices. Local
indices must be below the declared local count. HALT must appear at the end.

The maximum encoded size is 9,000,016 bytes. The decoder checks exact length with
overflow-safe arithmetic before allocating the instruction vector. It rejects unknown
versions/opcodes, malformed operands, invalid branches/locals, and missing/nonterminal HALT.

## Native execution C ABI v1

The native library exports thangix_execute_bytecode_v1, declared in
include/thangix.h. It accepts a borrowed byte buffer, its exact length, a caller-selected
step budget, and a writable ThangixExecutionResult output structure.

The ABI accepts step budgets from 1 through 10,000,000. The output uses fixed-width
fields: value_kind 0 means no value, 1 means signed i64, and 2 means bool; value_i64
contains the integer or boolean 0/1. Step count and maximum stack depth are returned
for successful executions. Stable status codes distinguish invalid pointers, length,
budget, bytecode, step exhaustion, and VM execution errors.

The caller owns both buffers. The native function does not retain pointers or return
Rust-owned strings/allocations. The output is initialized on error paths when the output
pointer is non-null. The caller must provide valid, aligned buffers and must not overlap
the input and output buffers. The VM has no filesystem, network, process, or host imports.

## Trust boundary

The Python encoder is not a security boundary. Rust independently validates magic,
version, exact byte length, counts, opcodes, operands, jumps, locals, and resource limits
before execution. Malformed or unsupported records fail closed.

## Status

Python encoding, Rust decoding, and the bounded in-process/C ABI execution entry point
are implemented. Python-to-Rust library loading and invocation remain separate integration
steps. No performance improvement is claimed.
