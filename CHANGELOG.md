# Changelog

## 1.0.4 — Runtime diagnostic consistency

- Assign stable codes at runtime error producer sites for invalid control flow, missing struct members, missing dictionary keys, invalid operations, and unsupported internal nodes.
- Add regression coverage for runtime error-code families and EOF-terminated strings.
- Make parser expression/property-name errors carry explicit codes and token locations.
- Update diagnostic documentation to describe the completed code families.
- Add `E2011` for unknown standard-library functions and members.
- Add `E2012` for standard-library operation failures while retaining `E2002` for invalid input types.
- Add regression tests for standard-library diagnostic classification.
- Assign stable diagnostic codes and actionable hints at the StandardLibraryError boundary.
- Preserve standard-library diagnostic codes and hints when converting errors into runtime diagnostics.
- Audit all ten standard modules for unknown APIs, invalid arguments, arity errors, and operation failures.
- Add cross-module regression tests covering E2002, E2004, E2005, E2011, and E2012.
- Document standard-library diagnostic codes in the API reference.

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
