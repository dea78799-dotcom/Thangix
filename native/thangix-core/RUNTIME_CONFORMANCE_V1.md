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
- Native execution errors are surfaced to the caller. Automatic fallback and
  CLI selection are intentionally deferred until conformance coverage is broader.

## Verification

The Rust CI job builds the shared library and runs
`tests/test_native_runtime.py` against it. The test compares native results
with `Interpreter.evaluate` for arithmetic, comparisons, equality, boolean
negation, and short-circuit logic.

The ordinary Python test matrix skips this integration test when no native
library path is configured. A skipped test is not counted as native-runtime
verification.

## Known semantic boundary

The Python runtime supports integers up to its configured 4096-bit value limit.
The v1 native VM uses checked signed 64-bit integers. Expressions that overflow
i64 must not be silently treated as semantically equivalent. This test suite
currently covers only values representable in i64; overflow policy and a safe
Python fallback are a separate compatibility task.
