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

## Verified IR lowering slice

The next implementation stage is deliberately bounded. It consumes the existing target-independent `native/thangix-core/src/ir.rs` model by source inclusion, without adding Cranelift to the core crate's dependency graph.

Current supported lowering:
- The complete current verified IR control-flow model: multiple basic blocks, unconditional jumps, boolean branches, block parameters, and loop backedges.
- `ConstI64` and `ConstBool`.
- Signed checked add, subtract, multiply, and negate.
- Integer equality, boolean equality, signed integer comparisons, and boolean negation.
- Scalar return values and unit return.
- A private object-function ABI of `i32 fn(i64 *output)`: zero means success; status 13 preserves the current VM arithmetic-overflow status.

Every non-entry IR block receives the private output pointer followed by its declared block parameters. Jump and branch edges explicitly forward those values. Checked arithmetic uses Cranelift's signed overflow-result instructions and branches to a status-return block; continuation block parameters preserve the current block-local SSA values. Arithmetic must never silently wrap.

Still out of scope:
- Locals, division, remainder, indirect calls, recursion, external imports, memory access, and host capabilities.
- Runtime loading or execution of emitted machine code.

Object-emission tests validate that the supported CFG shapes lower and produce valid target objects. An additional x86-64 Linux CI parity harness links and executes generated functions for 323 supported THXB programs (103 fixed cases, 192 seeded expression/CFG cases, and 28 additional edge-case CFG cases), then compares result values and overflow status codes with the existing VM. The matrix covers checked add/subtract/multiply across signed boundary pairs, negation boundaries, integer equality and all four ordered comparisons, every boolean equality combination, boolean negation, nested conditional branches, loop backedges/block parameters, chained SSA arithmetic, and unit returns. AArch64 Linux CI still only emits and inspects the x86-64 object; it does not execute it. The 192 seeded generated cases comprise 64 integer expression trees, 32 comparison expressions, 16 boolean compositions, 48 conditional CFGs with branch-merge values, and 32 one-iteration loop CFGs with a carried integer block parameter and checked arithmetic. The 28 additional edge-case CFG programs comprise 8 nested four-predecessor merge cases, 2 branch-local overflow cases (including the non-overflowing alternate path), 16 branch-plus-one-backedge loop cases, and 2 checked-overflow loop-body cases. Each parity failure reports the exact encoded THXB bytes in hexadecimal to make the case reproducible. The x86-64 C-ABI harness surrounds its 64-bit output slot with guard words and checks both after execution; it also verifies that overflow and Unit returns leave the output slot unchanged. Backend tests assert that undefined return values and mismatched function result types are rejected by the verifier before object emission. Fixed seeds make generation reproducible; expression depth is capped at 3 and each program at 128 instructions. The loop generator deliberately performs at most one backedge before taking its exit edge, so the harness remains bounded. This is bounded deterministic generation, not random fuzzing or a general proof of semantic equivalence, and it does not authorize runtime integration.

## Required executable spike

1. Construct a Cranelift object module for `x86_64-unknown-linux-gnu`.
2. Lower a verified Thangix IR scalar function.
3. Emit relocatable object bytes to a file.
4. Inspect the artifact and assert ELF format and x86-64 machine architecture.
5. Run the same test from an AArch64 Linux CI runner.
6. Keep the AArch64 host test separate from the Android/Termux device acceptance test.
7. Record compiler version, Cranelift crate versions, build duration, artifact size, and target metadata.

Generated machine code may execute only inside the isolated x86-64 CI test harness. Direct-call lowering remains a research spike: do not add JIT, executable-memory loading in the runtime, linking into the Python runtime, or a default backend switch.

## Acceptance gates

- [ ] Cranelift dependency line selected with an explicit MSRV decision.
- [x] Isolated spike crate builds with a committed lockfile and `--locked` CI commands.
- [x] x86-64 Linux host emits a valid x86-64 ELF relocatable object.
- [x] AArch64 Linux host emits the same target architecture object.
- [ ] Termux/AArch64 device build is tested before Android/Termux support is claimed.
- [x] Verified IR lowering supports the current verified IR control-flow model, including branches, jumps, block parameters, and loop backedges.
- [x] Single-block scalar lowering preserves checked signed-overflow status.
- [x] Object metadata is checked on x86-64 and AArch64 Linux build hosts.
- [x] An x86-64 Linux differential harness executes 323 supported THXB programs (103 fixed cases, 192 seeded expression/CFG cases, and 28 additional edge-case CFG cases) and compares results/status codes against the VM.
- [x] Verified IR modules lower typed direct calls to local Cranelift functions, with I64/Bool/Unit results and callee status propagation tested in the isolated x86-64 harness.
- [x] Existing Native Core remains buildable at Rust 1.74; no MSRV change was made.
- [x] No runtime, CLI, Python fallback, Type System, or public language semantics change.

## Decision

**Cranelift remains the preferred candidate, not yet the selected production backend.** The isolated object-emission prototype demonstrates that both x86-64 Linux and AArch64 Linux build hosts can produce the requested x86-64 ELF relocatable object. If the Rust-version or Termux constraints cannot be met without destabilizing the core, retain the backend abstraction and reassess LLVM or a later Cranelift release line.

## Prototype status

The isolated prototype lives at `native/backend-spike`. It lowers verified scalar IR with multi-block control flow, block arguments, loop backedges, checked arithmetic, and verified direct-call modules; it emits an exported entry function plus local callees and validates ELF64, little-endian encoding, relocatable object type, and x86-64 machine ID. The object is inspected by `readelf`. An x86-64 CI harness executes generated functions for 323 supported THXB programs (103 fixed cases, 192 seeded expression/CFG cases, and 28 additional edge-case CFG cases) and compares their results/status codes against the VM; no runtime loading or execution path is introduced.

The committed lockfile was recovered from the successful CI artifact and compared byte-for-byte between the two host jobs. Both copies were identical (SHA-256: `9db0c48c273ac7673620677da7012745feb341b1652833bb784812b117c795e1`). The workflow uses `cargo test --locked` and `cargo run --locked`.

Android/Termux remains untested. NB-3 is not complete until a separate Termux device acceptance test is completed, the remaining production dependency/MSRV decision is made, and full CFG lowering is validated.

## ELF symbol, relocation, and cross-host artifact gate

The Cranelift workflow now performs additional independent ELF checks on both Linux build hosts:
- The symbol table must contain `thangix_spike_answer` as a globally bound, default-visible function.
- Undefined global symbols are rejected, preventing this standalone spike object from silently depending on an unresolved external global.
- `readelf -rW` records the relocation table for inspection alongside the ELF header and symbol table.
- A downstream CI job downloads both host artifacts and requires the emitted x86-64 ELF object and committed `Cargo.lock` to be byte-identical using `cmp`; SHA-256 values are printed in the job log.

This is a deterministic comparison for the pinned source, lockfile, and CI toolchain environment. It is not a universal reproducible-build guarantee, a complete x86-64 ABI conformance suite, or evidence of Android/Termux support. The AArch64 Linux job still emits and inspects an x86-64 object without executing it.


## Strict ELF structure gate

The CI inspection now treats the current standalone scalar object as an explicit ELF contract:
- ELF64, little-endian, relocatable (ET_REL), x86-64 machine.
- A non-empty .text section marked allocatable and executable (AX).
- Exactly one thangix_spike_answer symbol matching FUNC, GLOBAL, and DEFAULT, with a non-zero symbol size and a defined section index.
- No undefined global symbols.
- Relocations are restricted to `R_X86_64_PLT32` direct calls to defined local `thangix_spike_function_N` symbols; undefined global symbols are rejected.

The zero-relocation requirement is intentionally scoped to the current backend-spike output. If a later lowering feature introduces legitimate external or section relocations, that contract must be revised with an explicit relocation allowlist and tests rather than weakening the check silently. These checks validate the emitted object structure; they do not certify a complete platform ABI or runtime loader.


## C ABI conformance v1

The x86-64 Linux parity harness now compiles its C11 caller with strict warnings enabled (-Wall -Wextra -Werror). Compile-time assertions verify the no-argument entry-point type is exactly int32_t (*)(int64_t *), status width is 32 bits, value width is 64 bits, and the output slot is correctly aligned. The caller invokes the symbol through the typed function pointer and retains the existing leading/trailing guard checks.

A focused -O2 executable matrix checks signed i64 output (including i64::MIN), Bool widening to an i64 output slot, Unit return leaving the output sentinel unchanged, and overflow status 13 leaving the output sentinel unchanged. The existing broader no-argument parity corpus continues to run through the unoptimized caller. Typed I64/Bool argument passing is covered separately by the parameterized ABI tests below. This remains a targeted x86-64 Linux check, not a complete System V ABI certification: variadic calls, callbacks, stack unwinding, and execution on AArch64 are out of scope.


## C ABI invalid-argument safety v1

The private entry point checks its first output-pointer argument before entering the lowered IR. A null pointer returns status 14, does not execute the IR body, and does not write an output value. Status 13 remains reserved for checked arithmetic overflow. The x86-64 executable harness exercises null-pointer rejection at both -O0 and -O2. This remains a private test ABI contract, not a public or production runtime interface.


## Typed function arguments v1

Verified IR functions now declare an ordered list of input types. This first slice supports I64 and Bool only. THXB's local-count field is used as the argument-slot count by the parameterized IR builder: LoadLocal reads a typed function argument and StoreLocal remains unsupported. The builder rejects argument-count mismatches and Unit parameters. The VM's execute_with_args initializes those local slots, enabling differential comparison without changing the behavior of the existing execute entry point.

The private C ABI is int32_t fn(int64_t *output, typed_args...). It supports up to five input arguments in this spike; I64 maps to the platform's 64-bit integer ABI class and Bool maps to an 8-bit value corresponding to C bool. The output pointer remains the first argument and is validated before entering the IR. Function arguments are forwarded through every lowered source block, CFG edge, and checked-arithmetic continuation. Tests execute the generated x86-64 function at -O0 and -O2 and compare results/statuses with the VM for I64, Bool, and branch cases.

This is deliberately not a complete public calling convention or ABI certification. The executable harness runs on x86-64 Linux only. AArch64 Linux CI builds and inspects the x86-64 object; it does not execute that object. Runtime integration, JIT, dynamic loading, stack arguments beyond the five-argument cap, and Android/Termux support remain out of scope.


## Verified module and direct-call lowering v1

The target-independent IR now has a verified module model with module-local function IDs, typed signatures, and direct-call instructions. Module verification checks every function, validates call targets and exact parameter/result signatures, and rejects direct or mutual recursion in v1. Indirect calls and external imports remain unsupported.

The Cranelift backend declares every module function before defining any body. Function 0 is exported as `thangix_spike_answer`; remaining functions use local symbols named `thangix_spike_function_N`. Each function retains the existing private C ABI: `int32_t fn(int64_t *output, typed_args...)`. A caller allocates an 8-byte aligned temporary result slot for each call, passes it as the callee's output pointer, checks the returned status, propagates nonzero statuses unchanged, and reads the result only after success. I64 results load directly; Bool results narrow from the callee's widened i64 output; Unit results do not read the temporary slot. The caller's own output remains untouched when a callee returns an error.

The x86-64 Linux executable harness covers I64 argument/result calls, Bool argument/result calls, Unit calls followed by checked arithmetic, and overflow propagation at both `-O0` and `-O2`. The current exact-head CI run reports 55/55 x86-64 tests passing. AArch64 Linux CI compiles and emits the same x86-64 module object but does not execute it.

The sample object emitted by the workflow now contains an actual direct call. Its ELF contract permits only `R_X86_64_PLT32` relocations targeting defined local `thangix_spike_function_N` symbols. The workflow also requires at least one defined local callee symbol, rejects undefined global symbols, and compares the complete object and lockfile byte-for-byte across x86-64 and AArch64 Linux build hosts. This is a narrow direct-call relocation allowlist, not a general relocation or platform ABI certification.

This PR does not add VM module execution or VM/native differential parity for function modules. Those are separate follow-up work. No runtime integration, JIT, default backend switch, or Android/Termux support claim is introduced.
