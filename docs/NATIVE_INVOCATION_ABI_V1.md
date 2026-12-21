# Native Invocation ABI v1

Status: **Design proposal; not a production runtime contract**
Scope: formalize the generated-object entry convention already exercised by the native adapter harness. This document does not authorize loading generated code in the Thangix runtime.

## 1. Current implementation boundary

The Cranelift adapter emits relocatable ELF objects for `x86_64-unknown-linux-gnu` and `aarch64-unknown-linux-gnu`. The exported entry symbol is currently `thangix_entry`; additional module functions are local symbols. The adapter returns an owned `ObjectArtifact` containing target-triple metadata and object bytes.

The test harness links an emitted object with a C program and invokes the entry symbol. This proves the object-level calling convention on the tested host architectures. It is not a runtime loader, JIT, executable-memory manager, or stable public API yet.

## 2. Entry function contract

The current generated entry function uses the platform C calling convention and has this conceptual C signature:

```c
#include <stdint.h>

/* One declaration per generated module, with zero to five scalar parameters. */
int32_t thangix_entry(int64_t *result_out, /* typed scalar parameters */);
```

The first argument is always a pointer to an 8-byte result slot. Remaining arguments are passed by value in source parameter order.

| Thangix type | C ABI representation | Contract |
|---|---|---|
| `int` / `i64` | `int64_t` | Signed 64-bit integer |
| `bool` | `uint8_t` | Zero is false; nonzero is true |
| `unit` | no parameter representation | Not supported as a parameter |

Constraints in the current lowering:
- At most five source parameters per generated function.
- The result slot must be non-null, writable, and aligned for `int64_t`.
- The result slot is caller-owned and must remain writable for the duration of the call.
- The callee does not retain the result pointer.
- The caller must treat the result slot as valid only when the returned status is `EXEC_STATUS_OK`.
- Integer results are written as signed 64-bit values. Boolean results are widened to 64-bit zero or one.
- A unit-returning function does not write a result value; callers must ignore the slot on success.
- The current generated code leaves the result slot unchanged on failure. Callers must not depend on its previous contents as a result.

The ABI is target-specific: the object and caller must use the same target architecture, operating system ABI, and compatible linker conventions. V1 currently means Linux ELF on x86-64 or AArch64 only.

## 3. Status model

The generated entry function returns a signed 32-bit status. The symbolic names below match private constants in the current lowering implementation; they are not yet published in a public C header:

| Status | Value | Meaning |
|---|---:|---|
| `EXEC_STATUS_OK` | 0 | Execution completed successfully |
| `EXEC_STATUS_ARITHMETIC_OVERFLOW` | 13 | Checked integer arithmetic overflow |
| `EXEC_STATUS_INVALID_ARGUMENT` | 14 | Required result pointer is null |

A nonzero status means no result is available. Internal direct calls propagate a callee's nonzero status to the entry caller. These are generated-code invocation statuses, not compiler diagnostics and not the separate THXB VM C-ABI status table.

Future additions must allocate new numeric values without changing the meaning of existing values. Unknown nonzero statuses must be treated as failure by callers.

## 4. Ownership and lifetime

### Implemented today
- `emit_object` and `emit_bytecode_object` return an `ObjectArtifact` that owns its `Vec<u8>` object bytes.
- Borrowed IR and bytecode inputs are consumed only during compilation; the adapter does not retain their pointers.
- `ObjectArtifact::into_bytes` transfers ownership of the object byte vector to the caller.
- The native CLI writes the object through a same-directory temporary file and renames it only after successful compilation.

### Not implemented
- Loading or linking an object inside the Thangix runtime.
- Mapping executable pages or changing memory permissions.
- Resolving runtime symbols, unloading modules, or tracking loaded-code handles.
- A runtime loader that consumes and validates the THXM v2 artifact manifest before linking; the CLI now emits this manifest with ABI version, target triple, entry symbol, object size, CRC32, and SHA-256.
- A runtime-owned invocation context, cancellation handle, or resource-accounting object.

The future loader must own the loaded module handle and keep executable mappings alive for every in-flight call. Unload must not occur while a call can still execute code from that module. Object bytes may be released after a successful link only when the linker no longer references them.

## 5. Error and resource boundaries

The current generated function has no filesystem, network, process, or host callback imports. Its current observable runtime failures are the status values in Section 3. Compilation failures remain typed `BackendError` values before an artifact is returned.

The current generated entry ABI has no instruction fuel parameter, cancellation channel, or wall-clock timeout. The bounded THXB VM's step budget does not automatically apply to generated native code. Therefore, a future runtime loader must not claim VM-equivalent resource limits until it adds and tests an enforceable native execution budget or process isolation.

No fallback may replay a program after native execution has begun unless the runtime can prove that no externally observable side effect occurred. The current restricted IR has no host side-effect imports; that restriction must remain explicit until a capability model exists.

## 6. Compatibility policy

- Treat the current entry signature and status meanings as **proposed V1**, not as a promise that every future backend already implements them.
- Do not silently change parameter order, widths, result-slot semantics, calling convention, entry symbol, or status meanings.
- Any incompatible change requires a new ABI major version and a separately named entry contract; old artifacts must be rejected rather than guessed.
- The current THXM v2 metadata and validation contract is documented in [Native Artifact Manifest v2](NATIVE_ARTIFACT_MANIFEST_V2.md), with v1 retained for backward decoding. SHA-256 detects content changes when the manifest is trusted, but neither SHA-256 nor CRC32 authenticates the producer.
- The loader must reject unknown ABI majors, unsupported targets, malformed manifests, mismatched hashes, and missing entry symbols before execution.

## 7. Required gates before runtime integration

The following work is still required before this proposal can become a supported runtime ABI:

1. Publish a C header that declares the generated entry contract and fixed-width status constants.
2. Add cross-language layout and calling-convention tests for zero through five parameters, all supported scalar types, integer/boolean/unit results, and invalid argument cases.
3. Add tests proving output-slot behavior on success, overflow, and propagated callee failure.
4. Add and verify authenticated provenance (for example, signed manifests or a trusted distribution channel); SHA-256 content integrity is implemented, but producer authenticity is not.
5. Select and review a linker/loader strategy for Linux x86-64 and AArch64, including relocation policy and W^X memory permissions.
6. Define loaded-module ownership, concurrent invocation, in-flight call tracking, unload safety, and deterministic cleanup.
7. Define enforceable native resource limits and cancellation behavior; do not reuse VM step-limit claims without equivalent enforcement.
8. Run security review and exact-head CI on both supported architectures before enabling any runtime path.
9. Keep the VM as the default execution path until parity, safety, and rollback behavior are independently demonstrated.

## 8. Explicit non-goals

This proposal does not implement JIT compilation, dynamic library loading, executable memory allocation, arbitrary FFI, host callbacks, Android/Termux support, runtime backend auto-selection, or performance claims. The existing VM/Python runtime remains the supported production execution path.
