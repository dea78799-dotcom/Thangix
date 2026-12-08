# NativeBridge Release Readiness

Status: **release candidate audit; not yet a stable public API**.

This checklist evaluates the host-side NativeBridge and THXR integration present in
Phases F–L. It does not authorize a source-language API expansion, platform adapter,
or release declaration.

## 1. Compatibility contract

- The original `NativeBridge(adapter, functions, capabilities=())` construction remains
  valid. `schema_registry` is an optional final parameter.
- Existing scalar ABI names and validation remain unchanged: `i32`, `u32`, `i64`,
  `u64`, `f32`, `f64`, `bool`, `string`, and `void` results.
- The owned `bytes` ABI and `native.buffer_*` standard-library operations remain
  available without exposing borrowed memory or zero-copy behavior.
- The language-facing entry point remains `native.call(function_id, arguments)`;
  function IDs and capabilities are registered only by the trusted embedding host.
- THXR schema descriptors, registry objects, and records remain host APIs. They are
  not constructible or registerable from Thangix source.

## 2. Security and resource invariants

- No dynamic library loading, arbitrary symbol lookup, JNI, raw pointers, callbacks,
  arbitrary memory access, or user-defined `.thx` imports.
- Every call checks the registered function and its required capability.
- Argument count remains bounded at 32; attempted calls remain bounded at 100,000
  per bridge.
- Strings remain bounded at 65,536 UTF-8 bytes. Each owned buffer and each THXR record
  remains bounded at 1 MiB.
- Combined bytes/record wire input plus output remains bounded by one shared 1 MiB
  call budget. Oversized inputs are rejected before adapter invocation.
- Adapters receive owned immutable buffers. Record outputs are fully validated before
  becoming host-visible values.
- `close()` rejects new calls and waits for admitted calls; adapter/library lifetime
  remains owned by the embedding host.

## 3. Diagnostic contract

- `E3001–E3004`: lookup, arity, type, and value failures.
- `E3005`: standard I/O or trusted native host-bridge failure, including closed or
  unavailable bridge and adapter failure.
- `E3009`: standard-library or NativeBridge resource/call limit exceeded.
- `E3101`: malformed or schema-invalid THXR record data. This codec error is
  normalized through NativeBridge and can reach the calling Thangix diagnostic.
- Diagnostics must preserve the calling source location and actionable hint.

The Phase I implementation note saying `E3101` was not exposed described the codec
before Phase J integration. It is superseded by Phase J: codec failures are normalized
as `NativeBridgeError` with code `E3101`.

## 4. Verification gates

| Gate | Required evidence | Current audit result |
|---|---|---|
| Scalar ABI compatibility | Existing scalar bridge tests and legacy constructor usage | Covered by current test suite; no signature break found |
| Bytes ABI compatibility | Owned-buffer, conversion, C/Rust fixture tests | Covered by Phase G and H |
| THXR wire compatibility | Golden-vector tests plus independent C and Rust fixtures | Covered by Phase I and K |
| Schema integration | Exact schema/version lookup, immutable registry, round-trip and malformed-output tests | Covered by Phase J |
| Resource and lifecycle safety | Mixed input/output budgets, preflight, immutable copies, close/failure cleanup | Covered by Phase L |
| Cross-platform CI | Python 3.10 Ubuntu, Python 3.12 Ubuntu, Python 3.12 Windows; examples pass | Phase L exact head passed 3/3 jobs |
| Documentation consistency | README, standard-library and THXR diagnostics agree | Corrected by this audit |
| Distribution/package build | A declared package build configuration and reproducible artifact | Not present in audited repository; remains a release blocker if publishing an installable package |

## 5. Release decision

NativeBridge is suitable for continued controlled host-integration testing, but this audit
does **not** declare it a stable public API or a production-ready native runtime.

Before a stable release:
1. The dependent NativeBridge PR chain must be reviewed and merged in order by an
   explicitly authorized maintainer.
2. The full test matrix must pass on the final commit that lands on the release branch.
3. The public host API and its compatibility policy must be documented and versioned.
4. If distributing installable packages, add and verify the package metadata/build
   pipeline; the current repository is run from source and has no `pyproject.toml`
   or `setup.py`.
5. No platform-specific adapter should be implied by this release. Android NDK, Rust,
   C/C++ toolchain integration and Termux 2 remain separate host implementation work.

No production runtime changes are required by the findings in this audit.
