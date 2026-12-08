# Changelog

## Unreleased

- Add PEP 517/setuptools packaging metadata for the `thangix-lang` Python distribution, deriving the package version from `thangix.__version__` and registering the `thangix` CLI command.
- Add CI validation that builds wheel and source distributions, installs the wheel without runtime dependencies, and smoke-tests the installed CLI outside the repository.
- Document source installation, reproducible distribution builds, versioning, release gates, and the requirement to resolve package-name availability and licensing before public publication.

- Add a capability-gated native bridge for host-registered fixed-signature scalar functions; no dynamic library loading, arbitrary symbol lookup, or raw pointer access is exposed.
- Add strict ABI argument/result validation, per-function capability checks, UTF-8 bounds, call limits, and normalized native adapter diagnostics.
- Verify the bridge against a compiled C shared-library fixture on Linux using a test-only adapter with fixed symbol bindings; keep dynamic loading out of the Thangix runtime.
- Add an explicit NativeBridge close lifecycle: closure is idempotent, blocks new calls, preserves host ownership of adapters, and permits already-admitted calls to finish.
- Expose `native.call()` only when an embedding host injects a trusted bridge; add regression tests and standard-library documentation.
- Add a Phase E design proposal for owned byte buffers and portable structured-data encoding.
- Add immutable owned native byte buffers with a 1 MiB per-buffer and per-call aggregate limit, strict byte-array conversion helpers, and a fixed `bytes` NativeBridge ABI type; no borrowed memory or zero-copy access is exposed.
- Verify the owned `bytes` ABI against repository-controlled C and Rust fixtures using fixed test-only adapters, explicit pointer/length boundaries, checked output lengths, binary/empty payloads, and the exact 1 MiB aggregate call limit.
- Specify the proposed THXR v1 structured-record wire format, canonical little-endian encoding, host-owned schema registry, strict decoder rejection rules, and shared 1 MiB resource budget. Design only; no runtime feature or source syntax added.
- Implement the internal THXR v1 codec and immutable record values with schema validation, canonical bounded encoding, strict full-record decoding, and regression coverage. No source syntax or native-call integration is exposed.
- Add an immutable host-owned THXR schema registry and schema-version-bound NativeBridge signatures. Record inputs are preflighted against the shared 1 MiB aggregate budget before marshalling; adapters receive only owned encoded buffers, and record results are fully decoded against the registered schema.
- Verify THXR v1 byte compatibility with fixed repository-controlled C and Rust fixtures. Both independently validate a golden record's header, schema/version, field count, payload length, integer, boolean, and UTF-8 field bytes; malformed headers and boolean encodings are rejected. Test-only adapters keep pointer/length handling outside Thangix source and runtime. No source syntax or native loader is added.
- Expand NativeBridge stability regression coverage for mixed record/bytes aggregate-budget preflight, record/bytes input-output budget combinations, immutable copying from non-contiguous memoryviews, and active-call cleanup after adapter failures.
- Document the NativeBridge release-readiness gates, preserve the legacy scalar bridge contract, and align README/standard-library diagnostics for native host failures, resource limits, and THXR codec errors.


## 1.4.0 — Smart diagnostic suggestions

- Suggest a likely visible identifier for misspelled variables and assignments.
- Suggest built-in function names when a call contains an unknown identifier.
- Suggest existing struct fields and methods for misspelled member access.
- Suppress suggestions when no sufficiently close or unambiguous candidate exists.
- Display suggestions separately from stable diagnostic codes and existing hints.
- Add regression coverage for positive, unrelated, and ambiguous matches.


## 1.3.0 — Runtime call-stack diagnostics

- Add language-level stack traces for uncaught runtime errors across nested function and struct-method calls.
- Show each call site with its source file, line, and column while preserving the original failing statement location and stable diagnostic code.
- Preserve call stacks for uncaught `throw` values and report the original throw location.
- Keep caught runtime errors isolated so their frames cannot leak into later failures.
- Add regression tests for nested calls, caught-error isolation, top-level errors, and uncaught throws.


## 1.2.0 — CLI diagnostics

- Add stable CLI diagnostic codes `E4001–E4005` for missing, inaccessible, unreadable, invalid UTF-8, and incorrectly named source files.
- Route CLI source-loading and interpreter failures through the shared diagnostic formatter.
- Reuse `run_source()` in the CLI to keep command-line and embedded execution behavior consistent.
- Add `--version` and disable ambiguous abbreviated CLI options.
- Add CLI regression tests for file loading, diagnostic output, version reporting, and successful execution.

## 1.1.0 — Standard-library diagnostics

- Add stable standard-library diagnostic codes `E3001–E3009` with actionable hints.
- Preserve diagnostic codes and hints when standard-library failures propagate through the runtime.
- Attach the calling statement location to standard-library diagnostics.
- Add regression tests for module lookup, argument count/type, math, JSON, random, list, input, and sandboxed file errors.
- Preserve the latest input, collection, runtime-size, and cross-platform file-path hardening from main.
- Document the standard-library diagnostic code family.

## 1.0.4 — Runtime diagnostic consistency

- Assign stable codes at runtime error producer sites for invalid control flow, missing struct members, missing dictionary keys, invalid operations, and unsupported internal nodes.
- Add regression coverage for runtime error-code families and EOF-terminated strings.
- Make parser expression/property-name errors carry explicit codes and token locations.
- Update diagnostic documentation to describe the completed code families.

## 1.0.3 — Diagnostic source rendering

- Align CLI diagnostic carets with tab expansion, combining marks, and East Asian wide characters.
- Clamp caret placement to the visible source line while preserving the reported source column.
- Add regression tests for tabs, Unicode width, combining marks, and long columns.

## 1.0.2 — Diagnostics hardening

- Allow diagnostic producers to supply explicit stable error codes and hints.
- Preserve legacy error classification for existing lexer, parser, and runtime call sites.
- Preserve exception classes and human-readable exception messages.
- Guard diagnostic source excerpts against out-of-range line and column values.
- Expand diagnostics regression tests for explicit codes, location preservation, and formatter boundaries.
- Update the package version and documentation to 1.0.2.

## 1.0.0

- Add structured diagnostics with error codes, source locations, source excerpts, and hints.
