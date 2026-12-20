# Runtime Conformance v1

## Goal

Prove that the experimental Rust VM returns the same values as the existing
Python interpreter for the exact expression subset accepted by the native
compiler. Python remains the behavioral reference and default runtime.

## Boundary

- Inputs are parsed by the existing Thangix lexer and parser.
- Only expressions accepted by `thangix.native_compiler` may be sent to Rust.
- The Python bridge encodes THXB v1 and calls the documented C ABI through
  `ctypes`.
- The shared-library path is explicit (`THANGIX_NATIVE_LIBRARY` or a function
  argument); the bridge never searches the working directory for native code.
- Unsupported expressions remain on the Python interpreter.
- Native errors other than the dedicated arithmetic-overflow status are
  surfaced to the caller; they are never converted into fallback results.

## Overflow compatibility

- The Python runtime supports integers up to its configured 4096-bit value
  limit; the Rust VM uses checked signed 64-bit arithmetic.
- The C ABI reports checked arithmetic overflow with the dedicated status
  `THANGIX_EXEC_ARITHMETIC_OVERFLOW` (13), distinct from malformed bytecode,
  step-limit exhaustion, and other VM errors.
- `execute_expression_compatible` falls back to Python for compile-time
  incompatibilities (including literals outside i64) and this specific runtime
  overflow status.
- The native compiler special-cases the signed i64 minimum literal so that
  `-9223372036854775808` is representable even though its positive magnitude
  is not an i64 value.
- The accepted native expression subset contains only literals and pure
  unary/binary operations. Consequently, an overflow cannot occur after a
  partial external side effect; Python can safely evaluate the original AST.
- Generic native errors, ABI/load failures, and step-limit errors are not
  silently retried in Python.

## Verification

The Rust CI job builds the shared library, runs Rust unit/ABI tests, and runs
the Python-to-Rust conformance suite against that freshly built library.
Coverage includes i64 boundaries, addition/subtraction/multiplication overflow,
the signed minimum literal, and exact Python fallback results.

The ordinary Python test matrix skips native integration tests when no native
library path is configured. A skipped test is not counted as native-runtime
verification.
