# Native Backend Architecture v1

Status: **Design proposal**
Scope: Thangix native code generation after THXB v1 and Runtime Conformance v1.
Dependency: stacked on the current Overflow Compatibility v1 work (PR #90). This document does not merge or change that dependency.

## 1. Decision summary

Thangix will keep its Python implementation as the semantic reference while introducing a separate native compilation pipeline:

`Thangix source -> Python frontend -> THXB v1 -> verified Rust decoder -> backend IR -> target code generator -> object file`

The first backend milestone is deliberately narrow:

- Input: verified THXB v1 programs produced by the existing compiler.
- Initial compilable subset: the same side-effect-free integer/boolean expression subset currently accepted by `thangix/native_compiler.py`.
- First object target: x86-64 Linux ELF.
- Later target: AArch64 Linux ELF, after target-independent IR and x86-64 conformance are stable.
- Output: relocatable object file, not a complete executable and not a JIT code buffer.
- Python remains the fallback for unsupported operations and values outside the native i64 range.

**Provisional code-generator choice:** evaluate Cranelift first behind a Thangix-owned backend interface. Do not expose Cranelift types in the compiler's public interfaces or serialized formats. LLVM/ Inkwell remains an alternative if a measured feature or optimization requirement justifies its larger toolchain footprint. The final dependency/version decision is a gate before implementation, not part of this design approval.

## 2. Existing baseline

The repository currently has three distinct layers:

1. Python frontend: lexer, parser, AST and tree-walk interpreter.
2. THXB v1: a bounded binary bytecode format with constants, locals, arithmetic, comparisons, branches, stack operations and halt.
3. Rust VM: validates and executes THXB using checked signed i64 arithmetic; the Python runtime remains the reference and supports integers up to its 4096-bit limit.

The current Rust VM is not a native machine-code backend. Its bytecode instructions are interpreted by a VM loop. The current Python native compiler emits THXB for a restricted expression subset; it does not emit machine instructions.

The native backend must not silently change the default CLI/runtime, the language's dynamic semantics, or the Python interpreter's behavior.

## 3. Pipeline and ownership

| Stage | Owner | Responsibility |
|---|---|---|
| Lexing / parsing | Python frontend | Produce the existing AST and diagnostics |
| Eligibility analysis | Python compiler | Reject unsupported or potentially effectful expressions before native execution |
| THXB emission | Python compiler | Emit the existing versioned bytecode contract |
| Bytecode verification | Rust core | Decode and validate the complete THXB program before lowering |
| IR construction | Rust backend layer | Convert verified bytecode into target-independent control-flow IR |
| IR verification | Rust backend layer | Check types, definitions, block edges, terminators and resource bounds |
| Machine-code lowering | Backend adapter | Lower verified IR to a selected target ISA |
| Object emission | Backend adapter | Emit relocatable object bytes and metadata |
| Linking / execution | Deferred | A later milestone; not required for the first object-emission milestone |

The serialized THXB format remains the frontend/backend boundary for v1. Backend IR is an internal compiler representation and is not a public file format.

## 4. Backend IR v1

Use a small typed SSA-style control-flow IR. It is an implementation representation, not a user-visible static type system. It must not revive or depend on the deferred Type System v1 project.

### 4.1 Types

Initial value types:

- `I64`: signed 64-bit integer.
- `Bool`: canonical boolean.
- `Unit`: no value, used for control-flow-only instructions.

Initial function result types are `I64` or `Bool`. There is no pointer, aggregate, string, float, dynamic object, closure, exception, or user-defined type in the first subset.

### 4.2 Instructions

Initial IR operations:

- Constants: `const_i64`, `const_bool`.
- Integer arithmetic: `add_checked`, `sub_checked`, `mul_checked`, `neg_checked`.
- Comparisons: `eq_i64`, `eq_bool`, `lt_i64`, `le_i64`, `gt_i64`, `ge_i64`.

Equality accepts two operands of the same type (`I64` or `Bool`), matching the current THXB VM. Ordered comparisons are integer-only. `!=` is represented as equality followed by `not_bool`, matching the current bytecode compiler.
- Boolean operation: `not_bool`.
- Control flow: `jump`, `branch_bool`, `return`.

Checked arithmetic is mandatory. The backend must not emit wrapping or undefined-overflow behavior as a substitute for Thangix semantics. A checked operation either produces an in-range `I64` or transfers to a dedicated overflow exit path that returns the established overflow status to the host wrapper; it must not rely on a hardware trap or return a fabricated numeric value.

Division and modulo are excluded from the first native subset until divide-by-zero and signed-minimum divided by -1 behavior are explicitly specified and tested across Python and native execution.

### 4.3 Control-flow form

Each function consists of numbered basic blocks. Every block:

- Has zero or more typed block parameters (SSA values).
- Contains zero or more non-terminator instructions.
- Ends in exactly one terminator: `jump`, `branch_bool`, or `return`.
- May only reference values defined in the block or passed as block parameters.
- Must be reachable only through verified predecessor edges.

The initial expression compiler may emit one block for straight-line expressions. The IR still defines branches so short-circuit boolean operations can be represented without eager evaluation.

### 4.4 Verification invariants

Reject IR before code generation if any of the following holds:

- A value is used before definition or with a mismatched type.
- A block has no terminator or more than one terminator.
- A branch target does not exist.
- A branch condition is not `Bool`.
- A return value does not match the declared result type.
- A checked arithmetic instruction has non-`I64` operands.
- Instruction, block, value, or edge counts exceed explicit limits.
- Control-flow edges or block parameters are inconsistent.

Do not rely on backend library verification as the only validation layer. Thangix must run its own verifier first.

## 5. Integer semantics and fallback

Python's bounded arbitrary-precision integer behavior remains authoritative. The first native backend uses signed i64 machine operations only.

- Literals outside signed i64 are ineligible for native compilation and use Python before native execution begins.
- Native checked add/subtract/multiply/negate report overflow through a dedicated result status.
- The current compatible-execution helper may retry the original AST in Python only for the supported pure expression subset.
- Do not retry arbitrary programs after a native trap or partial execution. Once side effects, I/O, mutation, calls, or externally visible state are supported, fallback requires an explicit deoptimization/state-reconstruction design.
- Generic backend errors, invalid bytecode, ABI failures, unsupported target errors and resource-limit errors must remain visible; they must not be disguised as Python fallback.
- Keep the 4096-bit Python integer limit and its diagnostics unchanged.

The object-code prototype must prove that checked arithmetic exits are observable by the host wrapper and do not return a corrupted value.

## 6. Backend boundary

Define a Thangix-owned interface conceptually equivalent to:

```rust
pub struct TargetSpec {
    pub triple: String,
    pub cpu: String,
    pub features: Vec<String>,
}

pub struct ObjectArtifact {
    pub bytes: Vec<u8>,
    pub format: ObjectFormat,
    pub target: TargetSpec,
}

pub fn compile_verified_program(
    program: &DecodedProgram,
    target: &TargetSpec,
) -> Result<ObjectArtifact, BackendError>;
```

This is a design sketch, not an approved API signature. The implementation must avoid unnecessary string allocation and must validate target strings against the backend's supported target set.

The backend adapter owns all Cranelift/LLVM-specific objects. The rest of Thangix sees only Thangix IR, target descriptions, diagnostics and object artifacts. Never serialize backend-library internal IR as THXB.

## 7. Target and artifact policy

### First target

- Architecture: x86-64.
- OS / ABI: Linux GNU user-space ABI.
- Object format: ELF relocatable object.
- CPU baseline: conservative x86-64 baseline; do not enable AVX or other optional features by default.
- Relocation model and calling convention must be explicit and documented.
- No host-specific tuning unless the caller explicitly requests a compatible CPU profile.

### Second target

- Architecture: AArch64.
- OS / ABI: Linux GNU user-space ABI.
- Object format: ELF relocatable object.
- Add only after the same IR and semantic test suite passes on x86-64 and AArch64.

The host architecture and requested output target are separate. The current development environment includes Android/Termux on AArch64, so the compiler and backend build must remain usable on an AArch64 Linux/Android host without requiring a desktop LLVM installation. The first backend must be able to emit x86-64 Linux ELF from that host, or the project must provide a documented CI-based build path until local cross-target emission works. Cross-compilation must not assume that the build host can execute the generated object. A later linker/runner milestone will own execution and platform-loader concerns.

Windows, macOS, Android NDK ABI, PE/COFF, Mach-O, JIT execution and freestanding/no-OS targets are explicitly out of scope for Native Backend v1.

## 8. Runtime and ABI boundary

The first object-emission milestone is an offline compiler operation. It does not add a new C ABI entry point and does not return raw executable memory to Python.

Later runtime integration must define:

- A stable, versioned call ABI.
- Explicit ownership and lifetime for buffers and returned values.
- Error/status mapping, including arithmetic overflow.
- Stack alignment, register preservation and platform calling convention.
- Symbol visibility and relocation resolution.
- No implicit dynamic-library search from the current working directory.

Do not expose raw host pointers to Thangix source programs.

## 9. Testing and acceptance criteria

### Correctness

- Golden THXB inputs lower to deterministic Thangix IR.
- IR verifier rejects malformed blocks, types, values and control-flow edges.
- Every supported expression has matching Python, Rust VM and native results.
- Short-circuit operations do not evaluate skipped branches.
- Signed i64 boundary values and each overflow operation are tested.
- Native overflow is reported distinctly and Python fallback returns the exact reference result for eligible pure expressions.
- Unsupported bytecode is rejected before machine-code generation.
- Generated objects are inspected and linked in a controlled test harness before any claim that they execute correctly.

### Portability

- x86-64 Linux object emission is tested on CI.
- AArch64 object emission is tested in cross-target CI or on an AArch64 runner before it is marked supported.
- The build must not silently emit host-specific instructions beyond the selected target profile.
- Backend dependency versions are pinned and locked.

### Security and robustness

- Decode and verify before allocating backend structures from untrusted bytecode.
- Bound instruction, block, value, and output-object sizes.
- Never execute untrusted generated code as part of compilation tests.
- Keep compiler and execution errors distinct.
- No unsafe executable-memory allocation in v1.

### Performance

No speedup is claimed from object generation alone. Compare end-to-end compile time and execution time against the existing Rust VM only after a representative executable harness exists. Include small programs where compilation overhead may dominate.

## 10. Implementation milestones

1. **NB-0 — Design freeze:** approve IR operations, target contract, overflow exit behavior and backend candidate.
2. **NB-1 — IR model:** Rust IR data structures, deterministic formatting and verifier; no code generator dependency yet.
3. **NB-2 — THXB lowering:** verified THXB v1 to IR for the current expression subset; golden IR tests.
4. **NB-3 — Backend spike:** compare Cranelift and LLVM build complexity, supported target coverage, object emission and toolchain size. Select and pin one.
5. **NB-4 — x86-64 object emission:** emit ELF object files for supported integer/boolean expressions.
6. **NB-5 — Native execution harness:** link and run generated objects in isolated CI tests; compare against Python and Rust VM.
7. **NB-6 — AArch64 parity:** add AArch64 object generation and conformance.
8. **NB-7 — Runtime integration proposal:** only after parity and ABI review; default runtime remains unchanged until separately approved.

## 11. Explicit non-goals

- No Type System v1.
- No rewrite of the Python interpreter.
- No automatic native-runtime default or CLI behavior change.
- No JIT, executable-memory allocator, or dynamic code loading.
- No FFI, C ABI expansion, system calls, filesystem or network access from generated code.
- No loops, functions, closures, structs, exceptions, dynamic values or side-effecting operations in the first native subset.
- No claim of production-ready native compilation until generated objects are linked, executed and differentially tested.

## 12. Open design gates

Before NB-1 begins, confirm:

1. Whether the first object target is specifically `x86_64-unknown-linux-gnu` (recommended) or a broader x86-64 target family.
2. Whether Cranelift remains the preferred first backend after a minimal build/object-emission spike.
3. Whether the first native subset remains limited to the current pure expression compiler (recommended).

Until these gates are resolved, this document is the architecture proposal and no backend dependency is added.
