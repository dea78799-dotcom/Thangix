# Bytecode VM v0.1 — Architecture Proposal

## Status

Proposal only. The tree-walk interpreter remains the reference implementation and the default execution engine. This document authorizes no behavior change, default-engine switch, or performance claim.

## 1. Why introduce a VM

The current runtime recursively dispatches over parser AST nodes in `Interpreter.execute()` and `Interpreter.evaluate()`. This is simple and useful as a semantic reference, but each operation incurs Python-level type dispatch and recursive method calls. A bytecode VM can replace repeated AST traversal with a compact instruction stream and an instruction dispatch loop.

The benchmark baseline must be measured before and after any VM work on the same machine, Python build, workload, warmup, and repeat configuration. CI timing is not a performance threshold.

## 2. Design constraints

1. Preserve the current language semantics and public Python API.
2. Keep the tree-walk interpreter available as the reference engine.
3. Keep VM execution opt-in until differential tests, safety tests, and benchmark evidence justify a separate decision.
4. Never weaken execution limits, value limits, import allowlists, or diagnostic behavior to improve speed.
5. Do not add runtime dependencies.
6. Compile and validate the entire input program before executing any bytecode. Unsupported syntax must fail before observable side effects.
7. Every instruction carries source-location metadata or a stable source-map index.
8. VM execution-budget failures must be uncatchable by Thangix `try/catch`, matching the existing safety contract.

## 3. v0.1 scope

The first executable prototype is intentionally small:

- literals: integer, float, string, boolean, null;
- variable declaration, read, and assignment;
- unary `-` and `!`;
- arithmetic, comparison, equality, and short-circuit `and` / `or`;
- expression statements and `print`;
- lexical blocks and `if/else`;
- `while`, `break`, and `continue`.

Explicitly out of scope for v0.1: user functions and closures, structs and methods, imports and standard modules, `for`, arrays/dictionaries/indexing, `try/catch/throw`, package execution, and native code generation. The compiler must reject these constructs with a structured diagnostic before VM execution; it must not silently fall back mid-program.

## 4. Proposed modules

- `thangix/bytecode.py`: immutable instruction and compiled-program representations, opcode definitions, source-map entries.
- `thangix/compiler.py`: AST-to-bytecode compiler. It performs a complete support/structure validation pass before producing executable output.
- `thangix/vm.py`: stack-based execution loop, instruction pointer, operand stack, lexical environment frames, loop control, and VM budget.
- Existing `lexer.py` and `parser.py`: unchanged front end.
- Existing `runtime.py`: unchanged reference engine during the prototype. Shared semantic helpers may be extracted only in separately tested refactors.

The VM API should be explicit (for example, compile a parsed program, then execute the compiled program). The CLI must not change its default engine in this phase.

## 5. Initial instruction families

The exact encoding can change during implementation, but the first set should cover:

- constants and stack: `CONST`, `POP`;
- variables/scopes: `DEFINE`, `LOAD`, `STORE`, `ENTER_SCOPE`, `EXIT_SCOPE`;
- operations: `NEGATE`, `NOT`, arithmetic, comparison, equality;
- control flow: unconditional and conditional jumps with validated targets;
- output: `PRINT`;
- loop control: jumps to compiler-generated loop targets.

Short-circuit operators must compile to conditional jumps; they must not eagerly evaluate both operands.

## 6. Correctness and safety gates

Before implementation is considered complete:

- Differential tests compare VM and tree-walk observable output for every supported construct.
- Error tests compare error categories/codes and source locations where applicable.
- Tests cover lexical scope, assignment to enclosing bindings, short-circuit side effects, nested loops, break/continue, and invalid jump targets.
- A compile failure test proves unsupported syntax is rejected before any output or mutation occurs.
- Budget tests prove an infinite loop is stopped and the budget error cannot be caught.
- Stack invariants are checked: no underflow, valid instruction pointer, and expected stack depth at control-flow joins.
- The existing full unit suite remains green with the tree-walk engine unchanged.

The VM gets its own explicit step-budget contract. Exact step counts need not equal AST interpreter counts, but limits must reliably bound execution and must not be bypassable by language-level exception handling.

## 7. Performance evaluation

Use the reproducible benchmark added in `docs/BENCHMARKING.md`. Compare identical source-level work and verify result equivalence. Report raw samples, median, dispersion, Python/platform details, and the exact commit. Measure compile time separately from repeated execution so one-time compilation cost is not hidden.

No speedup target is promised. If the VM is not measurably faster for repeated execution, retain it as an experimental engine and investigate the profile before expanding scope.

## 8. Rollout sequence

1. Approve this architecture and freeze the v0.1 supported subset.
2. Add compiler and VM contract tests first (RED).
3. Implement the smallest passing bytecode pipeline (GREEN), then refactor.
4. Add differential, safety, diagnostics, and malformed-bytecode tests.
5. Benchmark the same workloads and retain the tree-walk engine as default.
6. Consider expanding language coverage only after v0.1 is stable.
7. Consider changing the default engine only in a separate proposal backed by test and benchmark evidence.

## 9. Known architectural risks

- Current semantics depend on dynamically chained `Environment` objects and closure capture. v0.1 avoids function compilation rather than prematurely choosing a closure representation.
- Existing execution limits count AST work, while a VM counts instructions. The VM budget is therefore a separate, documented contract.
- Source diagnostics rely on `Located` AST nodes and runtime location tracking. Source maps must preserve the failing source location through jumps.
- A partial VM can create semantic drift if it duplicates arithmetic, coercion, validation, or error logic. Keep the initial scope small and extract shared runtime primitives only with tests.

## Decision requested

Accept or revise the v0.1 scope and architecture before behavior-changing implementation. No code execution engine is introduced by this proposal.
