# User-Defined Module System v1 — Design Proposal

Status: Proposed; no runtime behavior changes.

## 1. Goals

Provide a controlled way for Thangix programs to import reusable user-authored libraries while preserving the existing trusted standard-library import path.

The first version must support:
- Stable module identity and immutable published versions.
- Explicit exports and namespaced imports.
- Deterministic dependency resolution with version constraints and cycle detection.
- Integrity verification before parsing or executing downloaded source.
- Offline execution after dependencies have been resolved and installed.
- Bounded source size, dependency depth, dependency count, parse work, and runtime steps.

Non-goals for v1:
- Arbitrary Python imports or host-language plugins.
- Runtime network access from a Thangix program.
- Native code, FFI, dynamic library loading, or executable artifacts.
- Automatic execution of install/build scripts.
- A claim that an in-process interpreter is a security sandbox for hostile multi-tenant code.

## 2. Current implementation

The parser currently represents imports as `Import(name: str)` and accepts one bare identifier after `import`. The interpreter handles that node by constructing a `StandardModule`. The standard-library registry is the only import source.

Consequently, user modules cannot be declared, resolved, versioned, or imported. The current design is intentionally fail-closed: unknown module names are rejected and import resolution does not search the filesystem or network.

## 3. Proposed source model

Keep the existing syntax for standard modules:

```thangix
import math
print(math.sqrt(81))
```

Add a separate, explicit syntax for package imports in a later implementation PR:

```thangix
import package "author/library" as library
print(library.format("hello"))
```

The quoted package identifier is a registry identity, not a filesystem path or URL. A version is selected by the project dependency manifest, not by executable source text. Aliases are local bindings only.

A module may expose only declarations explicitly listed in its manifest's export table. Private top-level declarations remain inaccessible to importers.

## 4. Package manifest

Use a strict JSON manifest named `thangix.package.json`:

```json
{
  "schema_version": 1,
  "name": "author/library",
  "version": "1.2.0",
  "language": "thangix",
  "entry": "src/main.thx",
  "exports": ["format", "VERSION"],
  "dependencies": {
    "author/text": "^1.1.0"
  },
  "files": {
    "src/main.thx": "sha256:<64 lowercase hex characters>"
  }
}
```

Validation rules:
- Reject unknown schema versions, duplicate keys, invalid names, invalid semantic versions, malformed hashes, and undeclared files.
- Reject absolute paths, drive-qualified paths, parent traversal, NUL bytes, and symlinks.
- Resolve every file under one canonical package root and verify its digest before parsing.
- Published versions are immutable. A changed package must use a new version.
- The manifest is metadata, not proof of publisher identity. Publisher signatures and account trust are a separate registry security layer.

## 5. Dependency planner

Resolve the complete dependency graph before execution.

Required behavior:
- Deterministic version selection from a lockfile.
- Exact package identity and version pinning in the lockfile.
- Explicit conflict errors; never silently select an incompatible version.
- Detect dependency cycles and report the full cycle path.
- Enforce configurable hard limits on graph nodes, edges, depth, manifest bytes, and total source bytes.
- Produce a canonical dependency plan that can be reviewed and hashed.
- Do not execute package code during resolution.

The registry may suggest versions, but the local resolver and lockfile are authoritative for a reproducible run.

## 6. Runtime and security boundary

The runtime must receive already-resolved, already-verified module source through a host-controlled resolver interface. The Thangix program itself must not choose arbitrary host paths or network locations.

Initial execution contract:
- Parse all module sources before executing the entry program.
- Build isolated module environments; do not leak private bindings into the importer.
- Cache module initialization once per resolved module identity within one program run.
- Reject duplicate module initialization under conflicting identities.
- Preserve the existing execution-step and call-depth budgets across module calls.
- Keep standard modules on their current trusted registry path.

Important: runtime budgets are not an OS security boundary. For a public multi-tenant website, execute untrusted programs in a separate worker process/container with OS-enforced CPU, memory, wall-clock, filesystem, and network restrictions. Never execute arbitrary user code inside the web server process. Do not expose host credentials or service-role database keys to workers.

## 7. Registry and website responsibilities

The website registry owns:
- Authentication and package ownership.
- Draft, review, publish, deprecate, and yank states.
- Immutable version records and package metadata.
- File upload validation and digest calculation.
- Publisher identity and future signature verification.
- Download authorization and abuse controls.

The language runtime owns:
- Manifest schema validation.
- Lockfile validation.
- Dependency graph validation.
- Content digest verification.
- Parsing, export enforcement, and bounded execution.

The registry must not be treated as a trusted execution environment. A published package is still untrusted source code.

## 8. Diagnostics

Reserve stable diagnostic families before implementation:
- E0501–E0509: package manifest and identity errors.
- E0510–E0519: dependency resolution, conflict, and cycle errors.
- E0520–E0529: integrity, signature, and package-file errors.
- E0530–E0539: export, namespace, and module initialization errors.

Every diagnostic should identify the package identity and source location where available, without exposing private registry credentials or local absolute paths.

## 9. Delivery sequence

1. Specify manifest and lockfile schemas; add parser/validator tests only.
2. Implement deterministic dependency planning as a pure component.
3. Add integrity-checked package source resolution behind a host interface.
4. Add module AST/import/export semantics with unit and integration tests.
5. Add isolated worker execution for the website; test resource and filesystem boundaries.
6. Add registry publish/review/version lifecycle and end-to-end tests.

Each stage is a separate focused PR. Do not enable user imports until all preceding validation and isolation gates are met.

## 10. Acceptance criteria

The feature is not complete until:
- Same lockfile and package bytes produce the same dependency plan.
- Invalid manifests, hashes, paths, versions, cycles, and exports fail closed.
- No import can read arbitrary files or initiate network access.
- Module initialization and namespace behavior are deterministic.
- Resource limits are enforced across the complete dependency graph and execution.
- Host secrets are unavailable to user code.
- Linux and Windows CI pass for supported Python versions.
- Website worker isolation is verified independently; interpreter unit tests alone are insufficient.

This document is a design proposal only. It does not enable user-defined imports or claim that the existing interpreter is safe for hostile multi-tenant execution.
