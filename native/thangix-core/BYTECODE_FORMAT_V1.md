# THXB Bytecode Envelope v1

THXB is the binary transport format between the Thangix frontend and native Rust VM.
The Python encoder emits bytes; the Rust decoder independently validates the entire
record before constructing instructions. Neither component invokes native execution by itself.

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
indices must be below the declared local count. HALT must appear exactly once at the end.

The maximum encoded size is 9,000,016 bytes. The decoder checks exact length with
overflow-safe arithmetic before allocating the instruction vector. It rejects unknown
versions/opcodes, malformed operands, invalid branches/locals, and missing/nonterminal HALT.

## Trust boundary

The Python encoder is not a security boundary. Rust independently validates magic,
version, exact byte length, counts, opcodes, operands, jumps, locals, and resource limits
before execution. Malformed or unsupported records fail closed.

## Status

Python encoding and Rust decoding are implemented. The decoder returns validated
instructions and local count, which can be passed to the in-process VM. The C ABI
execution entry point and Python-to-Rust invocation remain separate integration steps.
No performance improvement is claimed.