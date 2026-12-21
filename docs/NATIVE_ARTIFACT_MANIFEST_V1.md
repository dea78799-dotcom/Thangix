# Native Artifact Manifest v1

Status: **Legacy compatibility format; new artifacts use THXM v2**
Scope: identify and validate a generated native object before any future link/load step. The manifest does not load, link, or execute code.

## 1. Manifest fields

THXM v1 records (retained for decoding existing artifacts):

| Field | Representation | Rule |
|---|---|---|
| Magic | 4 bytes | ASCII `THXM` |
| Manifest version | u16 little-endian | Exactly 1 |
| ABI major | u16 little-endian | Must match the runtime's supported major |
| ABI minor | u16 little-endian | Must not exceed the runtime's supported minor |
| Target length | u16 little-endian | Byte length of UTF-8 target triple |
| Target triple | UTF-8 bytes | Must match the object and supported target |
| Object format | u8 | 1 = 64-bit little-endian ELF |
| Entry-symbol length | u16 little-endian | Byte length of UTF-8 symbol |
| Entry symbol | UTF-8 bytes | Must be `thangix_entry` |
| Object size | u64 little-endian | Exact object byte length |
| Checksum | u32 little-endian | CRC32 over the complete object bytes |

The encoding is deterministic. The decoder rejects unknown manifest versions, unknown object formats, invalid UTF-8, truncated fields, invalid metadata, and trailing bytes.

## 2. Validation order

`ArtifactManifest::validate_bytes` validates metadata and ABI compatibility, target identity, object length, checksum, and ELF header/architecture. A future loader must complete this validation before handing bytes to a linker. Passing validation does not make an object safe to execute; it only establishes that the bytes match this manifest and the supported structural contract.

The current supported target triples are `x86_64-unknown-linux-gnu` and `aarch64-unknown-linux-gnu`.

## 3. Checksum security boundary

V1 uses CRC32 because the adapter already depends on the small `crc32fast` crate. CRC32 detects accidental corruption and mismatched object bytes. It is **not cryptographic**, does not authenticate a producer, and must not be treated as protection against malicious artifact replacement or collision attacks.

THXM v1 is retained only for backward compatibility. Newly generated artifacts use THXM v2, which adds SHA-256 for content-integrity checking. SHA-256 does not authenticate the producer; see [Native Artifact Manifest v2](NATIVE_ARTIFACT_MANIFEST_V2.md) for the current security boundary. Do not describe the v1 CRC32 field as a secure content hash.

## 4. ABI compatibility

The ABI major must match exactly. An artifact minor version is accepted only when it is less than or equal to the runtime's supported minor version. Unknown manifest versions and unsupported targets are rejected; the loader must never guess or silently reinterpret an artifact.

The ABI version supplied when constructing a manifest is caller-provided metadata. It is not inferred from machine code. Callers must use the ABI version that was actually used to compile the artifact.

New artifacts are emitted as THXM v2 with CRC32 and SHA-256. See [Native Artifact Manifest v2](NATIVE_ARTIFACT_MANIFEST_V2.md) for the current format and integrity boundary.

## 5. Explicit non-goals

This implementation does not provide a shared-library loader, dynamic symbol resolution, executable-memory allocation, JIT, module lifecycle management, runtime invocation, native resource limits, sandboxing, producer authentication or artifact signatures. The VM/Python execution path remains the supported default.
