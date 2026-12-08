# Native Byte Buffer ABI Fixture Tests

These tests validate the existing immutable `bytes` ABI through controlled C and Rust
shared-library fixtures. They are integration tests for the trusted host adapter boundary,
not native loading functionality exposed by the Thangix language.

## Scope and safety boundary

- The fixtures are repository-controlled and export one fixed reverse-bytes function each.
- Only the Python test adapter loads the generated shared library and binds its known symbol.
- Thangix source receives and returns owned `NativeBuffer` values; it never receives a pointer.
- The adapter copies input bytes into temporary ctypes storage, supplies explicit lengths,
  validates the returned length against the output capacity, and copies the result into a
  new owned `NativeBuffer`.
- The temporary native pointers are valid only during the adapter call. The fixtures do not
  retain pointers or access memory beyond the supplied lengths.
- The existing 1 MiB per-buffer and aggregate per-call limits remain enforced by
  `NativeBridge`. The 512 KiB input plus 512 KiB output test reaches the exact aggregate
  limit.

## Running the fixture tests

Run the focused suite with `python -m unittest discover -s tests -p "test_native_bridge_bytes_ffi.py"`.

## Coverage

Both fixture suites cover binary data containing embedded NUL and high-bit bytes, empty
buffers, and a 512 KiB input/output round trip. C tests require Linux and `cc`; Rust tests
require Linux and `rustc`. Missing toolchains cause an explicit unittest skip. The
platform-independent NativeBridge tests remain responsible for the ABI validation and
resource-limit behavior on other platforms.

These fixtures do not add dynamic library loading, symbol lookup, pointer types, borrowed
buffers, zero-copy access, callbacks, JNI, `ctypes`, or `cffi` to Thangix source or runtime.
