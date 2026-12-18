# Changelog

## 1.7.0 — Read-only device metadata

- Add a portable `device` module for host name, OS release, CPU architecture/count, RAM, and working-filesystem capacity.
- Return `null` rather than invent manufacturer, model, manufacture date, or unavailable hardware values.
- Add regression tests for supported values, unavailable metadata, argument validation, and unknown APIs.


## 1.6.0 — Read-only network metadata

- Add the `network` standard module with host name, interface-name, and route-selected local IPv4 inspection.
- Keep the API read-only and dependency-free; no network requests, packet access, or process execution are exposed.
- Document that the selected local address is not guaranteed to be Wi-Fi-specific.
- Add regression tests for successful inspection, unavailable routes, invalid arguments, and unknown APIs.


## 1.5.0 — System runtime metadata

- Expose the host platform identifier through `system.platform`.
- Expose the host machine architecture through `system.architecture`, with a stable `unknown` fallback.
- Keep system metadata read-only and avoid exposing environment variables, process control, or unrestricted host access.
- Add regression coverage and document the standard-library v0.2.0 API.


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
