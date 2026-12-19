# THXB Bytecode Envelope v1

THXB is the binary transport format between the Thangix frontend and native Rust VM.
The Python encoder emits bytes only; it does not execute code or call native libraries.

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
indices must be below the declared local count.

The encoder rejects unknown opcodes, invalid operands, invalid jumps/locals, and any
program without a single terminal HALT. Maximum encoded size is 9,000,016 bytes.

## Trust boundary

The Python encoder is not a security boundary. Rust must independently validate magic,
version, exact byte length, counts, opcodes, operands, jumps, locals, and resource limits
before execution. Malformed or unsupported records must fail closed.

## Status

This specifies the Python encoder contract only. Rust decoding, a C ABI execution
entry point, and Python-to-Rust invocation remain separate integration steps.
No native execution or performance improvement is claimed.