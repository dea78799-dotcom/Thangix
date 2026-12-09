# Thangix System API v1 — Foundation Design

Status: Phase 1 design plus Phase 1.1 host-contract primitives. The internal Python contract is implemented and tested, but it is not registered as a Thangix standard module and performs no operating-system operations.

## 1. Purpose and scope

System API defines a narrow, host-mediated interface for future system operations. It is intended to support Linux hosts first and permit a later Android host adapter without putting platform-specific code in the interpreter.

This phase defines:
- the host adapter boundary and lifecycle;
- capability naming, grant and denial semantics;
- request/result and error contracts;
- resource-accounting requirements;
- compatibility and implementation gates.

This phase does not implement filesystem, environment, process, PTY, networking, async execution, Android integration, JNI, or a public Thangix source API. Phase 1.1 adds only the internal host contract and capability gate.

## 2. Current repository constraints

The baseline is main commit `695952fe72c687ba1a4bdfcd2d2fa7e4964e2367`.

- The main runtime is a Python tree-walk interpreter.
- The built-in `file` module is restricted to the project-local `.thangix_data` directory and bounded text operations.
- A separate security branch contains a stronger POSIX file-access implementation; it is not on main and must be reviewed/reconciled rather than copied or silently treated as shipped behavior.
- NativeBridge and THXR are developed on unmerged branches/PRs. This design must not assume those APIs are already available on main.
- Existing built-in-only import restrictions, rollback behavior, file sandboxing, and interpreter resource limits remain authoritative.

## 3. Layered architecture

```text
Thangix program (existing language surface; unchanged in Phase 1)
        |
        v
Future built-in System API facade
        |
        v
System API validator
  - operation allowlist
  - exact request validation
  - capability decision
  - quotas and deadlines
        |
        v
Host adapter contract (platform-neutral)
        |
        +---- Linux adapter (later)
        |
        +---- Android adapter (later)
```

The interpreter must not call arbitrary operating-system APIs directly. The adapter is injected by the trusted embedding host. A program cannot create, replace, enumerate, or reconfigure adapters.

## 4. Host adapter contract

The internal adapter contract exposes only host-registered, named, versioned operations. It is not exposed to Thangix source and does not provide a generic `call(name, arbitrary_args)` escape hatch.

Each operation definition specifies:
- stable operation identifier and API version;
- exact request schema and result schema;
- required capability;
- maximum request and response sizes;
- deadline and concurrency policy;
- cancellation and cleanup behavior;
- supported host platforms and explicit unsupported behavior.

The host owns adapter construction, configuration, and teardown. The System API layer owns validation, capability checks, resource admission, and normalized errors.

Adapters must be deterministic about ownership: returned values are copied into bounded, runtime-owned values before being exposed to the interpreter. No raw pointers, borrowed buffers, file descriptors, native handles, JNI references, or host object references become language values.

## 5. Capability model

Capabilities are explicit, deny-by-default grants supplied by the embedding host. A grant authorizes a specific class of operation, not unrestricted access to the underlying operating system.

Initial reserved names:

| Capability | Intended authority |
|---|---|
| `system.fs.read` | Read within a host-approved filesystem root |
| `system.fs.write` | Write within a host-approved filesystem root |
| `system.env.read` | Read an explicitly exposed environment view |
| `system.process.spawn` | Request a process from an approved executable policy |
| `system.process.control` | Observe or control a process created by this API |
| `system.pty.create` | Request a bounded pseudo-terminal session |

Rules:
1. Missing capability means deny.
2. Check capability on every operation, not only when a facade is created.
3. Never infer grants from the operating system user, current directory, or a prior successful call.
4. A capability cannot be widened by Thangix source or by data returned from an adapter.
5. Hosts may grant a narrower policy than the capability name suggests, such as one directory root or a fixed executable allowlist.
6. Error messages must not reveal secrets, host paths, environment values, or policy internals.

These names are reserved design identifiers. The CapabilityManager can grant/revoke identifiers for internal host-mediated tests, but no capability is exposed to Thangix programs or connected to an operating-system operation.

## 6. Request, result, and error contract

Requests and results must use a closed set of bounded primitive/structured values supported by the runtime. Every operation has a fixed schema; unknown fields and implicit coercions are rejected.

The internal error categories are:
- `E4001` — unknown or unsupported operation;
- `E4002` — invalid request shape or type;
- `E4003` — required capability not granted;
- `E4004` — host operation failed;
- `E4005` — operation deadline exceeded;
- `E4006` — resource quota exceeded;
- `E4007` — operation unsupported by this host adapter.

These are System API internal categories, not user-facing language diagnostics. E4001-E4004, E4006, and E4007 are emitted by the current contract layer; E4005 is reserved for future deadline enforcement and is not emitted yet. They are separate from the existing E0000/E0100/E2000/E3000 diagnostic families and must be reviewed before any future mapping into Thangix diagnostics.

Host exceptions must be normalized. Do not pass raw exception objects, stack traces, filesystem paths, command output, or sensitive environment data into diagnostics by default.

## 7. Resource and lifecycle invariants

Every operation must define and enforce:
- maximum request and response byte sizes;
- maximum concurrent operations;
- an operation deadline where applicable;
- cancellation semantics;
- deterministic cleanup on success, failure, timeout, and interpreter shutdown;
- bounded buffering and bounded diagnostic text.

Limits must be centralized or explicitly derived from existing runtime limits. Do not create independent limits that accidentally multiply the total resource allowance. No unbounded queue, background thread, process, PTY, or buffer may be created by a request.

A host adapter failure must not leave an operation slot, resource token, or lifecycle reference permanently held.

## 8. API-family boundaries and sequencing

### Phase 2 — Filesystem
- Reconcile the existing main `file` module with the separate cross-platform file-access security work before designing new public operations.
- Preserve the current project-local data root unless a separately reviewed host policy authorizes another root.
- Reject traversal, symlink escapes, hard-link attacks where applicable, non-regular targets, and over-limit reads/writes.
- Do not add unrestricted filesystem access.

### Phase 3 — Environment
- Expose an allowlisted, read-only environment snapshot.
- Define key-name validation, value-size limits, redaction, and platform normalization.
- Do not mutate the parent process environment.

### Phase 4 — Process
- Require an approved executable policy and argument-vector API; do not invoke a shell by default.
- Define stdin/stdout/stderr ownership, output limits, timeouts, process-count limits, termination, and wait semantics.
- Processes inherit no broader authority than the trusted host policy explicitly permits.

### Phase 5 — PTY
- Treat PTY as a separate interactive terminal subsystem built on a reviewed process lifecycle.
- Define session ownership, bounded input/output, resize semantics, closure, and terminal dimensions.
- Do not implement PTY before Process API lifecycle and cancellation are stable.

Networking and async/event-loop facilities are separate future designs, not implicit additions to this v1 foundation.

## 9. NativeBridge relationship

System API and NativeBridge solve different problems:
- NativeBridge transports fixed, host-registered native function calls with a bounded ABI.
- System API defines policy-governed operating-system services.

A future implementation may use a trusted host adapter internally, but it must not require NativeBridge to be merged first, expose NativeBridge registrations to programs, or use native calls as a way to bypass System API capability checks.

No JNI, dynamic library loading, arbitrary symbol lookup, `ctypes`, `cffi`, `dlopen`, raw pointers, callbacks, or user-defined `.thx` imports are authorized by this design.

## 10. Compatibility requirements

- No language syntax or semantics change in Phase 1.
- No change to the built-in-only import policy.
- No weakening of file sandboxing, rollback, or runtime limits.
- Existing `file`, `io`, and `system` behavior remains unchanged.
- New functionality is unavailable unless a trusted host explicitly injects and grants it.
- Unsupported host operations fail explicitly; they must not silently fall back to a less secure implementation.

## 11. Phase 1 acceptance gates

Phase 1.1 implementation currently provides:
1. Immutable operation descriptors with fixed request fields and response types.
2. A deny-by-default, thread-safe CapabilityManager with explicit grant/revoke operations.
3. A host adapter protocol injected by trusted embedding code.
4. Bounded JSON-compatible request/response copying, strict nested-value checks, and byte limits.
5. Normalized internal errors (E4001-E4004, E4006, E4007; E4005 reserved), call/concurrency limits, and close/wait lifecycle behavior.
6. Contract tests for authorization, schema validation, size limits, adapter failures, quotas, concurrency, and cleanup.

Remaining gates before any public runtime integration:
- Run the full existing suite and cross-platform CI on the exact implementation commit.
- Review the implementation and tests for concurrency, denial, and resource-accounting edge cases.
- Reconcile internal error categories with the diagnostics registry before exposing them to language users.
- Complete a security review before exposing any operation to Thangix source.

The current implementation is only a host-side contract layer. It does not make System API operations available to Thangix programs.

## 12. Non-goals

This design does not make Thangix an Android application builder, a terminal emulator, a package manager, a native compiler, or a replacement for an operating-system runtime. It does not implement Termux 2 or platform-specific Android services.
