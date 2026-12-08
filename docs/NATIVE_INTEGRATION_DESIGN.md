# Native Integration Foundation — Design

Status: architecture proposal with Phase B implementation proposed in PR #66 (open, unmerged). The current `main` branch does not yet contain the native bridge. PR #66 implements the language-side host adapter contract but does not load shared libraries or complete platform-native FFI.

## 1. Current repository baseline

The audited `main` commit is `695952fe72c687ba1a4bdfcd2d2fa7e4964e2367`.

- The interpreter is a Python tree-walk runtime, not a native compiler.
- The built-in `system` module reports host metadata; it does not manage processes or environment variables.
- The `io` module handles standard input/output.
- The `file` module is restricted to the project-local `.thangix_data` directory and bounded text operations.
- There is no native FFI implementation, dynamic-library loader, C ABI declaration system, or process/PTY API on `main`.
- PR #62 contains a proposed capability-gated `HostBridge` for web/GUI operations, but it is open and unmerged. It is not a native FFI and must not be treated as part of `main`.
- PR #61 and PR #64 are also open and unmerged. This design does not depend on them.

## 2. Design goals

1. Let an embedding host expose a deliberately small set of native operations to Thangix.
2. Keep platform-specific loading and ABI details outside the language interpreter.
3. Require explicit capability grants and a fixed symbol/function allowlist.
4. Convert values through a documented, bounded ABI; never expose raw process memory.
5. Preserve the existing built-in-only import policy and runtime resource limits.
6. Make the same language-facing contract usable by different trusted hosts without implementing Android UI or Termux.

## 3. Proposed architecture

```text
Thangix source
    |
    v
built-in module: native
    |
    v
Native API validator
  - module/function allowlist
  - argument count and exact types
  - capability check
  - bounded input/output values
    |
    v
NativeBridge interface
  - opaque library/function handles
  - normalized errors
  - no arbitrary operation dispatch
    |
    v
Trusted host adapter
  - platform-specific loader
  - ABI implementation
  - explicit library and symbol allowlist
    |
    v
Approved native library (C ABI)
```

The interpreter must not call `ctypes`, `cffi`, `dlopen`, JNI, or arbitrary host methods directly from Thangix code. The trusted embedding host owns loading, symbol resolution, and ABI invocation.

## 4. First supported ABI profile

The first milestone should support only a conservative C ABI profile:

- Scalar arguments and results: signed/unsigned integers of explicitly declared widths, finite 32/64-bit floating-point values, and booleans represented through a documented integer convention.
- Strings: UTF-8 input/output with explicit maximum byte lengths and clear ownership/copy semantics.
- Function signatures: fixed arity only; no variadic functions.
- Handles: opaque, runtime-issued identifiers; never expose pointer values to Thangix.
- Errors: stable Thangix diagnostics with a normalized native error category and no raw host exception leakage.

Defer pointers, caller-owned buffers, structs/unions, callbacks, variadic calls, arbitrary memory access, and ownership transfer until a separate memory-safety design and test suite exist.

## 5. Security invariants

- No library path or symbol name supplied by an untrusted Thangix program may trigger unrestricted loading.
- A host must register each permitted library and symbol before execution.
- A capability grant must be explicit, narrow, and checked on every call.
- A Thangix program may call only registered function IDs; it cannot enumerate arbitrary process symbols.
- Validate exact argument types; in particular, booleans must not silently pass as integers.
- Bound string sizes, collection sizes, nesting, integer widths, and call counts.
- Reject non-finite floating-point results and unsupported host objects.
- Never return raw pointers, file descriptors, JNI references, or native addresses as language values.
- Native calls are trusted-host operations, not a sandbox. Documentation must state that a permitted native function can have the authority of its host process.

## 6. Proposed language API shape

The public API should be declarative rather than exposing a general-purpose loader. Illustrative shape only; not implemented syntax:

```text
import native

let lib = native.open_registered("math_demo")
let result = native.call(lib, "add_i32", [20, 22])
native.close(lib)
```

The host's registration table—not the Thangix program—defines the actual library identity, symbol, ABI signature, required capability, and resource limits. The final API may change after a minimal prototype and review.

## 7. Implementation sequence

### Phase A — contract and threat model
- Approve the ABI profile, ownership rules, capability model, and error mapping.
- Define the adapter protocol and test doubles.
- Keep the feature unavailable by default.

### Phase B — language-side bridge — proposed in PR #66
- Add a dedicated native bridge interface and built-in `native` module.
- Add strict scalar argument/result marshalling, per-function capability checks, and stable diagnostics.
- Add regression tests for type confusion, missing capabilities, adapter failures, oversized values, unsupported ABI types, and invalid results.
- The first iteration uses host-registered function IDs; the trusted host owns the symbol table and ABI invocation. It is not yet merged into `main`.

### Phase C — native smoke fixture
- Build a tiny test-only C shared library exporting a few fixed-signature scalar functions.
- Test only through a trusted test adapter and registered symbols.
- Run platform-specific integration tests where a supported compiler/toolchain exists; keep ordinary CI tests deterministic.

### Phase D — broader systems APIs
- Design filesystem, process, environment, and PTY modules separately.
- Reuse the capability and diagnostics principles, but do not assume FFI automatically makes these APIs safe.
- Require path confinement for filesystem operations, process allowlists and lifecycle limits for process operations, and explicit environment-variable policies.
- Treat PTY as a separate terminal subsystem, not a thin alias for process spawning.

## 8. Non-goals

This proposal does not implement Android/Kotlin integration, JNI bindings, a Termux application, a terminal renderer, unrestricted process execution, arbitrary filesystem access, a package manager, or a native compiler.

## 9. Acceptance criteria for the first implementation PR

- No unrestricted dynamic loading or arbitrary symbol lookup.
- The allowlist and capability checks are tested at the language boundary.
- ABI types and UTF-8/string ownership are documented precisely.
- Forged or stale handles are rejected.
- Native errors are normalized without leaking host internals.
- A small native fixture passes an integration test on at least one supported development platform.
- Existing import restrictions, resource limits, and all current tests remain unchanged.
