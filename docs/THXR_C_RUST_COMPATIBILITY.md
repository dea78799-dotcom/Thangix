# THXR v1 C/Rust Compatibility Fixtures

These repository-controlled fixtures verify that the Python THXR v1 encoder emits the
same fixed wire representation accepted by independent C and Rust implementations.

## Fixed test schema

The fixture accepts exactly schema ID `0x1234`, schema version `2`, and three
schema-ordered fields: `count: i32`, `active: bool`, and `label: string`.
The golden record encodes `(-42, true, "hello")` and is compared byte-for-byte
before it crosses the native boundary.

Both fixtures validate the complete 20-byte header, schema identity, field count,
payload length, integer bytes, canonical boolean, string length, and UTF-8 payload.
The golden vector is 34 bytes total: a 20-byte header and a 14-byte payload. Its
little-endian signed integer is -42, the boolean byte is exactly 0x01, and the
string is the five UTF-8 bytes for `hello`.
They reject a modified header or invalid boolean and echo only the exact accepted
record. The tests also verify that malformed records are rejected by both native
implementations.

## Trust and platform boundary

- The C and Rust libraries are compiled only by the Python test suite from files in
  this repository.
- Only the test adapter binds the one fixed fixture function.
- Pointer and length arguments exist only inside this trusted test adapter boundary.
- Thangix source, compiler, runtime, and production NativeBridge APIs gain no native
  loader, symbol lookup, pointer type, borrowed memory, zero-copy access, callback,
  JNI, `ctypes`, or `cffi` capability.
- Fixtures require Linux plus `cc` or `rustc`; unavailable toolchains produce an
  explicit unittest skip. The regular Python codec and NativeBridge tests remain
  platform-independent.

Run with:

```sh
python -m unittest discover -s tests -p "test_native_records_ffi.py" -v
```
