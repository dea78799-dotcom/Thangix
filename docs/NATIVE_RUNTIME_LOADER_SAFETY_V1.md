# Native Runtime Loader Safety v1

Status: **Architecture proposal only; no object loading or native execution is implemented**
Depends on: Native Backend Adapter Integration v1, Native Invocation ABI v1, Native Artifact Manifest v2.
Scope: define the security and correctness gates for any future transition from generated relocatable objects to runtime invocation.

## 1. Decision and non-goals

The VM remains the default and supported runtime. Native object generation remains explicit opt-in. This proposal does not authorize adding a loader, JIT, executable-memory allocator, or runtime backend switch.

The current backend emits Linux ELF relocatable objects for `x86_64-unknown-linux-gnu` and `aarch64-unknown-linux-gnu`. It emits a THXM v2 sidecar containing ABI metadata, object size, CRC32, and SHA-256. The decoder retains THXM v1 compatibility.

SHA-256 proves content equality only when the manifest itself is trusted. It does not establish who produced an artifact. No unsigned object received from an untrusted source may be treated as trusted executable code.

Android/Termux, Windows, macOS, shared-library formats, JIT, host callbacks, and automatic runtime selection are explicitly out of scope until separately designed and tested.

## 2. Threat model

Treat the object file and manifest as untrusted input, even when they were downloaded together.

The design must account for:
- malformed or adversarial ELF headers, sections, symbols, strings, and relocation records;
- object/manifest substitution, stale manifests, and cross-target or cross-ABI artifacts;
- oversized files, pathological symbol/relocation counts, and parser resource exhaustion;
- unexpected undefined symbols, constructors, TLS, dynamic dependencies, or unsupported relocation types;
- linker/toolchain invocation abuse, environment and path injection, and temporary-file races;
- native code that hangs, crashes, consumes excessive resources, or attempts unauthorized host access;
- concurrent calls racing with module unload or replacement;
- unsigned artifacts whose SHA-256 digest is internally consistent but whose producer is unknown.

Out of scope for the initial loader are protection against a compromised kernel, compromised trusted signing keys, or a malicious administrator controlling the host.

## 3. Required admission pipeline

Admission must be fail-closed. Every stage returns a typed error and no later stage runs after a failure.

### Stage A — Provenance and manifest validation

Before parsing the object:
1. Enforce a small, explicit maximum manifest size.
2. Decode only supported THXM versions.
3. Verify ABI major/minor, target triple, object format, entry symbol, and object size.
4. Verify CRC32 and SHA-256 against the exact object bytes.
5. For artifacts crossing an untrusted distribution boundary, require an authenticated provenance envelope. The future signature must cover a canonical encoding of all security-relevant manifest fields, including the SHA-256 digest, ABI version, target, object format, and entry symbol.
6. Verify the signature against an explicit trust store with key identifiers, rotation, expiry/revocation policy, and a defined failure mode.

Do not add a private signing key to the compiler, CLI, repository, or client application. Signing belongs to a controlled release/distribution service. Local development may use an explicit development trust mode that cannot be enabled silently in production.

THXM v2 remains unsigned. A future signed format must use a new manifest version and must not reinterpret the v2 byte layout.

### Stage B — Structural object validation

Use a maintained ELF parser and impose resource limits before allocating from untrusted length fields. Do not write a custom general-purpose ELF loader.

For the initial restricted backend, reject unless all required invariants hold:
- ELF64, little-endian, relocatable object, and exact supported machine architecture;
- expected entry symbol with the exact ABI shape;
- bounded section, symbol, string-table, and relocation counts and sizes;
- only explicitly reviewed section types, symbol bindings, and relocation types;
- no unexpected undefined symbols or external dependencies;
- no constructors/destructors, initialization arrays, TLS, executable stack request, or writable-and-executable segment/section requirements;
- no duplicate or ambiguous entry symbols;
- no unsupported relocation, symbol visibility, or object feature.

The allowlist must be derived from actual emitted artifacts on both architectures and versioned with the backend. Unknown features are rejected, not ignored.

### Stage C — Linking boundary

The first implementation must prefer a separately supervised linker process over an in-process general-purpose linker.

Requirements:
- invoke a fixed, configured executable with an argument vector; never interpolate shell commands;
- use a private per-build temporary directory with restrictive permissions and collision-resistant names;
- pass only required environment variables and use controlled input/output paths;
- cap object size, linker output size, wall-clock time, and temporary storage;
- capture bounded diagnostics and remove temporary files on success, failure, and cancellation;
- never search the current working directory or arbitrary user paths for runtime libraries;
- pin and record the linker/toolchain identity used for reproducible builds.

A linker subprocess is not, by itself, a sandbox. It reduces parser/linker exposure but does not make the resulting native code safe to execute.

### Stage D — Execution isolation

Native code is arbitrary machine code once executed. A thread timeout cannot safely stop a stuck in-process function.

The first production-capable execution design must use a supervised worker process with:
- an explicit, minimal IPC contract;
- no inherited secrets or unnecessary file descriptors;
- a restricted filesystem view and no network by default;
- OS-enforced CPU, memory, process, file, and wall-clock limits where supported;
- termination and cleanup on timeout, protocol violation, or crash;
- no automatic replay through the VM after native execution begins unless side-effect freedom is formally guaranteed.

If a platform cannot enforce the required isolation, native execution stays disabled on that platform. In-process loading is not an acceptable shortcut for untrusted artifacts.

### Stage E — Invocation and lifecycle

The worker must validate the ABI before invocation and expose only the documented scalar entry contract. No arbitrary host callback or FFI surface is allowed in the first release.

Module lifecycle requirements:
- each loaded module has an opaque owner-controlled handle;
- every invocation holds an in-flight reference;
- unload is rejected or deferred while calls are active;
- cancellation and worker termination complete before mappings or temporary resources are released;
- replacement never mutates code that an active call may be executing;
- failures leave the VM available for new requests, but never replay a request whose native execution may have had effects.

## 4. W^X and memory policy

Any future executable mapping must follow write-xor-execute:
- memory is never writable and executable at the same time;
- code is fully relocated and validated before executable permission is granted;
- executable pages are read-only after finalization;
- no writable alias to executable pages remains;
- all permission transitions and mapping failures are checked;
- module teardown releases mappings only after the in-flight call count reaches zero.

Prefer a platform linker/loader that enforces these properties over custom memory mapping. The worker-process boundary remains mandatory for untrusted native code even when W^X is correctly implemented.

## 5. Compatibility and platform policy

The loader must reject unknown manifest versions, ABI majors, target triples, object formats, and relocation types. It must never guess a target from the host or reinterpret an artifact from another ABI.

Initial platform claims remain limited to Linux x86-64 and AArch64 where the full admission, linker, isolation, and lifecycle test matrix passes. Android/Termux requires a separate design for Android ELF/bionic compatibility, linker availability, sandbox capabilities, and device-specific resource enforcement.

The VM remains the semantic reference. Native support must not silently change language behavior, integer overflow semantics, boolean representation, unit-result handling, or status propagation.

## 6. Required verification matrix

Before any runtime execution feature can be enabled, add automated tests for:

1. Valid v2 manifest and exact object digest on both architectures.
2. Legacy v1 decoding policy, including whether unsigned legacy artifacts are accepted only in development mode.
3. Modified object with unchanged manifest; modified manifest; modified digest; recomputed CRC32 with stale SHA-256.
4. Wrong ABI, target, entry symbol, object size, object format, and unsupported manifest version.
5. Truncated and oversized ELF metadata, invalid offsets, malformed strings, duplicate symbols, unsupported relocations, and unexpected imports.
6. Constructor/TLS/executable-stack/W+X rejection.
7. Linker timeout, nonzero exit, missing output, oversized output, and cleanup after every failure.
8. Worker timeout, crash, memory exhaustion, protocol violation, and denied filesystem/network access.
9. Concurrent invocation and unload races, including cancellation during an active call.
10. Differential VM/native behavior for all supported instructions and error statuses on x86-64 and AArch64.
11. Exact-head locked CI, formatting, Clippy with warnings denied, and dependency isolation for the stable core.

Fuzz the manifest decoder and ELF admission parser with bounded inputs. Fuzzing must run in a separate job with explicit time and memory limits.

## 7. Rollout gates

- **Gate 0 — Current state:** object generation, THXM v2 SHA-256 validation, sidecar CLI, and host harness. No runtime loader.
- **Gate 1 — Admission library:** bounded manifest and ELF structural validation only; no linking or execution.
- **Gate 2 — Linker worker:** supervised linking to a non-executable output artifact; no runtime invocation.
- **Gate 3 — Isolated execution prototype:** worker-process invocation with resource controls and VM differential tests.
- **Gate 4 — Security review:** independent review of parser, signature/provenance, linker boundary, isolation, W^X, lifecycle, and failure handling.
- **Gate 5 — Opt-in release:** explicit user opt-in, platform allowlist, telemetry-free local operation, and VM fallback only before native execution begins.

Each gate requires its own Draft PR, threat-model review, test evidence, and explicit approval. Do not combine gates into one large unreviewable change.

## 8. Acceptance criteria for this proposal

This document is a design deliverable only. It is complete when the architecture, trust boundaries, failure behavior, platform limits, test matrix, and rollout gates are explicit and consistent with the existing ABI and manifest contracts.

It does not make Native Runtime Loader readiness 100%; implementation and security review remain separate milestones.
