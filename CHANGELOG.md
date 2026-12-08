# Changelog

## 1.0.2 — Diagnostics hardening

- Allow diagnostic producers to supply explicit stable error codes and hints.
- Preserve legacy error classification for existing lexer, parser, and runtime call sites.
- Preserve exception classes and human-readable exception messages.
- Guard diagnostic source excerpts against out-of-range line and column values.
- Expand diagnostics regression tests for explicit codes, location preservation, and formatter boundaries.
- Assign stable codes directly at lexer failures, parser expectations and declaration validation, and core runtime error sites.
- Add dedicated runtime codes for invalid control-flow context, missing struct members, uncaught throws, unsupported internal nodes, and unknown standard modules.
- Document the diagnostic code families and add producer-level regression tests.
- Update the package version and documentation to 1.0.2.

## 1.0.0

- Add structured diagnostics with error codes, source locations, source excerpts, and hints.
