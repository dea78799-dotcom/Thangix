# Thangix Bytecode Specification — v0.1.0

## Status and scope

Bytecode v0.1 is an experimental, register-based execution format produced from the existing Typed IR → CFG → TAC pipeline. The in-memory bytecode structures are immutable Python dataclasses. The verifier and reference VM are implemented in the v0.8 feature branch.

This version is not a serialized binary file format, native machine code, a JIT, or a stable compatibility promise. The v0.7 interpreter and default CLI path are unchanged.

## Architecture decision

The VM uses virtual registers rather than an operand stack.

- TAC values such as `%0` and `%1` map deterministically to integer register indices.
- Named locals, parameters, and iterator state also receive function-local registers.
- Every function invocation owns an independent register frame.
- Control flow is represented by numbered basic blocks and explicit terminators.
- Calls create a new frame; return transfers one value (or no value) to the caller.

This model fits the existing TAC representation and avoids introducing stack-depth bookkeeping in the first VM implementation.

## Program layout

A `BytecodeProgram` contains the entry module and modules in dependency order. A module contains its identity, import declarations, and function/record declarations.

A `BCFunction` contains:
- Function name, typed parameters, parameter-register indices, and return type.
- Entry block ID.
- A stable tuple mapping register indices to virtual register names.
- Basic blocks, exported status, and entry status.

A `BCBlock` contains ordered instructions and exactly one terminator.

## Operand model

- Register operands are non-negative integer indices within the function's register frame.
- A `CONST` instruction carries one immediate literal operand; it does not read a register.
- Function and record names are symbolic names resolved against the current module and its explicit imports.
- Branch targets are basic-block IDs within the same function.
- Type names are retained on instructions and terminators for runtime checks and diagnostics.

## Instruction set

| Opcode | Meaning |
|---|---|
| `constant` | Load an immediate literal into a destination register |
| `unary` | Apply numeric negation or boolean negation |
| `binary` | Arithmetic, comparison, equality, and logical operation |
| `cast` | Explicit numeric conversion |
| `call` | Call a named user function |
| `builtin` | Invoke a supported built-in (`output`, `range`) |
| `record_construct` | Create a zero-argument record value |
| `field_get` | Read a record field |
| `index_get` | Read an array or text index |
| `array` | Construct an array value |
| `iterator_init` | Create an iterator for a supported array or text value |
| `declare` | Initialize a local register and optional constant flag |
| `store` | Assign an existing mutable local |
| `store_field` | Assign a record field |
| `store_index` | Assign an array element |
 
## Terminators

| Terminator | Meaning |
|---|---|
| `jump` | Unconditional branch to one block |
| `branch` | Branch on one boolean register to true/false blocks |
| `iterator_branch` | Fetch the next iterator value, bind the loop variable, or exit |
| `return` | Return no value or one typed value |
| `unreachable` | Trap if control reaches a statically unreachable block |

## Runtime semantics

- `i32`, `i64`, `f32`, and `f64` use the shared numeric implementation from `numeric.py`.
- Integer overflow, invalid conversions, and division/remainder by zero raise runtime errors.
- Integer division truncates toward zero.
- `f32` rounds to binary32 after conversion and arithmetic.
- Arrays and records use Python-managed runtime values in this reference VM.
- The VM enforces a shared instruction-step limit and a maximum call depth.
- The VM has no native memory access or unsafe pointer instruction.

## Verification

The verifier checks:
- Exactly one valid entry function in the declared entry module.
- Unique block IDs and an existing entry block.
- Register bounds for parameters, destinations, and register operands.
- Known instruction and terminator opcodes.
- Required operand counts and destination rules.
- Existing branch targets and correct target counts.
- Boolean branch conditions and function return types.

The v0.1 verifier is structural. It does not yet perform full control-flow definite-assignment analysis, register liveness analysis, or proof of type safety for maliciously constructed bytecode. Only compile bytecode from a successfully type-checked module graph.

## API

```python
from thangix.v08.bytecode import compile_project
from thangix.v08.module_loader import ModuleLoader
from thangix.v08.vm import BytecodeVM

graph = ModuleLoader("examples/v08").load("main.thx")
program = compile_project(graph)
BytecodeVM(program).run()
```

The normal `python -m thangix --v08 ...` command still uses the existing v0.8 interpreter. Bytecode execution is currently exposed through the Python API and is not yet a CLI mode.

## Known limitations

1. Bytecode has no stable serialized binary encoding or file extension.
2. No native backend, JIT, optimizer, SSA conversion, debugger, or package manager is included.
3. Logical `and` / `or` currently lower as ordinary TAC binary operations; unlike the tree-walk interpreter, the bytecode VM does not yet guarantee short-circuit evaluation. This semantic mismatch must be fixed before bytecode can be treated as fully conformant.
4. TAC currently represents local variables by source names. Shadowed locals with the same name in nested scopes are not yet given distinct storage identities.
5. The VM is a Python-hosted reference implementation, not a sandbox for hostile bytecode and not a native Windows/Android runtime.
6. The v0.1 module resolver relies on the explicit source-module identity carried by typed IR imports; package loading and dynamic linking are not supported.

## Compatibility policy

Bytecode versioning is independent of the source language version. Any incompatible opcode, operand, frame, or control-flow change must increment the bytecode major version. Keep v0.7 and the current v0.8 interpreter behavior unchanged while bytecode remains experimental.
