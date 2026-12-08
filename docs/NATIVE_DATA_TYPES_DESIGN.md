# Native Data Types — Phase E Design

Status: Phase E design baseline; Phase F immutable owned-buffer implementation is tracked in PR #67. The scalar ABI remains unchanged, with the separately gated immutable `bytes` ABI type added alongside it.

## 1. Current boundary

The implemented NativeBridge profile supports fixed-signature scalar values and immutable owned byte buffers:
- Signed and unsigned 32-bit and 64-bit integers
- Finite 32-bit and 64-bit floating-point numbers
- Booleans
- UTF-8 strings bounded to 65,536 bytes
- Void results
- Immutable owned `bytes` buffers, bounded to 1 MiB per buffer and 1 MiB aggregate input plus output per call

The host owns native library loading, symbol resolution, ABI invocation, and adapter lifetime. Thangix source cannot supply library paths, symbols, pointers, or registrations. The bridge is not a sandbox.

This phase must not weaken those guarantees or make pointer values visible to Thangix.

## 2. Goals

1. Establish a portable data contract for future C and Rust interoperability.
2. Support structured values and binary payloads without exposing process memory.
3. Make ownership, lifetime, size limits, encoding, and failure behavior explicit.
4. Avoid compiler- and platform-dependent C struct layout as a language-level data format.
5. Preserve the current scalar ABI and add binary interoperability only through the separately bounded owned-buffer profile.

## 3. Proposed value model

### 3.1 Owned byte buffers

The first non-scalar value is an immutable, owned byte buffer. Phase F implements this bounded value and its language helpers; Phase G verifies C and Rust interoperability through controlled test fixtures. Structured records remain unimplemented.
- A buffer owns its bytes; it is never a view over arbitrary process memory.
- Input is copied or otherwise transferred into bridge-owned storage before native invocation.
- Output is copied into Thangix-owned storage before the native call returns.
- A buffer remains valid independently of the native function's stack frame and cannot outlive its owning Thangix value through a borrowed pointer.
- No raw address, pointer arithmetic, memory mapping, or pointer dereference is exposed.
- Mutability, slicing, and zero-copy transfer are deferred until separately justified and designed.

Phase F limits each buffer to 1 MiB and the combined byte-buffer inputs plus output of a single native call to 1 MiB. These limits are enforced at the NativeBridge boundary. Thangix source can construct buffers from byte arrays (up to the existing 100,000-item array limit), inspect individual bytes, and convert buffers back to arrays only when they contain at most 100,000 bytes.

### 3.2 Structured records

Structured data should use an explicit schema registered by the trusted host, not arbitrary C layout declarations from Thangix source.
- Named fields with deterministic order.
- Fixed-width integers, finite floats, booleans, and bounded UTF-8 strings only.
- No pointers, unions, nested dynamic containers, callbacks, or host object references.
- A schema identifier and version checked by the host before invocation.

The canonical interchange representation should be a versioned byte encoding with explicit field order, fixed endianness, and explicit string lengths. It must not depend on compiler padding, native alignment, or the host's in-memory struct layout. The host adapter is responsible for translating this representation to the target C or Rust ABI.

### 3.3 Strings

Keep the current scalar string contract unchanged: UTF-8, validated at the bridge boundary, maximum 65,536 bytes. Binary data must use the byte-buffer representation rather than being smuggled through strings.

## 4. Ownership and lifetime rules

- Thangix values own their language-visible data.
- Native code receives only host-managed temporary views valid for the duration of the registered call.
- Native code must not retain those temporary views after returning.
- Native results are copied into Thangix-owned values before returning to the interpreter.
- Persistent native resources, if ever needed, must use separate opaque host-issued handles with explicit capabilities and lifecycle APIs. Handles must not encode or reveal addresses.
- Closing a NativeBridge continues to reject new calls and wait for admitted calls; it does not implicitly destroy host-owned resources.

A future handle design requires its own stale-handle, cross-bridge, double-close, and resource-exhaustion tests.

## 5. Encoding and ABI rules

For the proposed serialized record/buffer profile:
- Choose one documented byte order; little-endian is the proposed default.
- Encode integer widths explicitly; reject out-of-range values rather than truncate.
- Encode booleans canonically as 0 or 1; reject other encodings.
- Encode floating-point values as IEEE 754 binary32/binary64 and reject NaN and infinities at the language boundary.
- Prefix variable-length fields with an explicit bounded length; validate lengths before allocation or copying.
- Reject truncated, overlong, malformed, unknown-version, and trailing-garbage encodings.
- Never reinterpret serialized bytes as a native struct without host-side schema validation and explicit conversion.

The exact wire format must be versioned and specified byte-for-byte before implementation.

## 6. Security and resource invariants

- The host registration table remains the sole authority for permitted native functions and schemas.
- Capability checks occur for every call, including calls using structured data.
- Thangix source cannot create registrations, select native symbols, or grant capabilities.
- All sizes are validated before allocation, copying, decoding, or native invocation.
- Per-buffer, per-call aggregate, per-bridge call-count, and interpreter execution limits remain enforced.
- Native adapters must not return arbitrary Python objects or host references as language values.
- No ctypes, cffi, dlopen, JNI, raw pointers, callbacks, variadic calls, or arbitrary memory access are added to the language runtime by this design.
- Native operations execute with the authority of the trusted host process; capability checks are not a sandbox.

## 7. Deferred decisions

The following must remain out of scope until there is a concrete use case and a separate review:
- Zero-copy or borrowed buffers
- Mutable shared memory
- Pointer and reference types
- Native callbacks and asynchronous native calls
- C unions, bitfields, compiler-specific packing, and arbitrary struct layout
- Nested dynamic schemas and unbounded collections
- Automatic library discovery or symbol lookup
- Persistent native resource handles
- Any new language syntax or implicit conversion rules

## 8. Implementation gates

Do not implement structured ABI values until all of the following are agreed and testable:
1. A byte-for-byte wire-format specification with versioning and malformed-input rules.
2. A precise ownership and lifetime contract for both arguments and results.
3. Aggregate memory accounting integrated with existing runtime limits.
4. Host-side schema registration and capability enforcement.
5. Cross-platform tests for encoding/decoding, bounds, invalid data, and lifecycle behavior.
6. C and Rust fixture tests that use fixed, repository-controlled functions and symbols; completed for the owned `bytes` profile by the test-only adapters documented in `NATIVE_BYTES_FFI_TESTING.md`.
7. Security review confirming no pointer or arbitrary memory capability is exposed to Thangix source.

## 9. Recommended next step

The scalar and owned-buffer ABI profiles are implemented and covered by language-level regression tests plus controlled C/Rust fixture tests. The next separate design gate is structured records: specify a byte-for-byte versioned wire format, malformed-input behavior, schema registration, and memory accounting before adding any runtime type or helper. Do not combine this work with process, filesystem, PTY, Android, or terminal-host features.
