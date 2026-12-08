# Changelog

## 1.0.3 — Diagnostic source rendering

- Align CLI diagnostic carets with tab expansion, combining marks, and East Asian wide characters.
- Clamp caret placement to the visible source line while preserving the reported source column.
- Add regression tests for tabs, Unicode width, combining marks, and long columns.
- Classify unknown standard-library functions and members with E2011.
- Classify standard-library operation failures with E2012 while retaining E2002 for invalid input types.
- Add regression tests for standard-library error classification.

## 1.0.2 — Diagnostics hardening

- Allow diagnostic producers to supply explicit stable error codes and hints.
- Preserve legacy error classification for existing lexer, parser, and runtime call sites.
- Preserve exception classes and human-readable exception messages.
- Guard diagnostic source excerpts against out-of-range line and column values.
- Expand diagnostics regression tests for explicit codes, location preservation, and formatter boundaries.
- Update the package version and documentation to 1.0.2.

## 1.0.0

- Add structured diagnostics with error codes, source locations, source excerpts, and hints.
