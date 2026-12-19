# Thangix Bytecode VM v1

## Status

This is an experimental, isolated execution engine. It is not yet connected to the
Thangix lexer, parser, Python interpreter, CLI, or Android adapter. No speedup is
claimed until identical source workloads are compiled and benchmarked end-to-end.

## Instruction model

Each decoded instruction is an `Opcode` plus one signed 64-bit operand. Version 1
supports integer and boolean values, local slots, checked integer arithmetic,
comparisons, conditional/unconditional branches, stack pop, and halt.

| Opcode | Operand | Stack effect |
|---|---|---|
| ConstInt | signed i64 | push integer |
| ConstBool | 0 or 1 | push boolean |
| LoadLocal | local slot | push initialized local |
| StoreLocal | local slot | pop into local |
| Add/Sub/Mul/Div/Mod | ignored | pop two integers, push integer |
| Neg | ignored | pop integer, push integer |
| Not | ignored | pop boolean, push boolean |
| Equal | ignored | pop two values, push boolean |
| Less/LessEqual/Greater/GreaterEqual | ignored | pop two integers, push boolean |
| Jump | instruction index | set program counter |
| JumpIfFalse | instruction index | pop boolean; branch when false |
| Pop | ignored | pop one value |
| Halt | ignored | return top stack value, if any |

## Limits and errors

- 1,000,000 instructions per program.
- 100,000 local slots.
- 65,536 values on the operand stack.
- Configurable execution-step budget.
- All jump targets are validated before execution.
- Integer arithmetic uses checked i64 operations.
- Division/modulo by zero, overflow, type mismatch, stack underflow,
  uninitialized locals, and missing halt are explicit errors.

The VM has no host imports, filesystem access, networking, process execution,
dynamic library loading, or user-controlled native pointers.

## Current integration plan

1. Keep the Python tree-walk interpreter as the behavioral reference.
2. Add a Python AST-to-bytecode compiler for the v1 supported subset.
3. Add a bounded binary bytecode envelope and C ABI entry point.
4. Compare VM results against the Python interpreter on shared conformance tests.
5. Benchmark only after semantic parity and safety limits are established.
