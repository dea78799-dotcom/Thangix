# Native Artifact Manifest v2

Status: **Implemented SHA-256 content-integrity metadata; no runtime loader**
Scope: identify and validate a generated native object before any future link/load step. The manifest does not load, link, or execute code.

## 1. Manifest fields

THXM v2 uses the deterministic little-endian binary encoding:

| Field | Representation | Rule |
|---|---|---|
| Magic | 4 bytes | ASCII `THXM` |
| Manifest version | u16 little-endian | Exactly 2 |
| ABI major | u16 little-endian | Must match the runtime's supported major |
| ABI minor | u16 little-endian | Must not exceed the runtime's supported minor |
| Target length | u16 little-endian | Byte length of UTF-8 target triple |
| Target triple | UTF-8 bytes | Must match the object and supported target |
| Object format | u8 | 1 = 64-bit little-endian ELF |
| Entry-symbol length | u16 little-endian | Byte length of UTF-8 symbol |
| Entry symbol | UTF-8 bytes | Must be `thangix_entry` |
| Object size | u64 little-endian | Exact object byte length |
| CRC32 | u32 little-endian | Fast accidental-corruption check over the complete object |
| SHA-256 | 32 bytes | SHA-256 digest over the complete object bytes |

The decoder rejects unsupported versions and formats, invalid UTF-8, truncated fields, invalid metadata, digest truncation, and trailing bytes.

## 2. Validation order

`ArtifactManifest::validate_bytes` validates metadata and ABI compatibility, target identity, object length, CRC32, SHA-256, and ELF header/architecture. A future loader must complete this validation before handing bytes to a linker.

Passing validation establishes that the object bytes match the supplied manifest and supported structural contract. It does not prove that the object is safe to execute.

## 3. Integrity and authenticity boundary

SHA-256 provides a strong content digest and detects object changes when the manifest is trusted. CRC32 is retained as a fast accidental-corruption check. Neither digest authenticates the producer: an attacker able to replace both the object and its manifest can calculate a matching digest.

Before artifacts cross an untrusted distribution boundary, add a signature or authenticated provenance mechanism and verify it against a trusted key or identity. Do not treat an unsigned SHA-256 manifest as proof of origin.

## 4. Backward compatibility

The decoder continues to accept THXM v1 manifests containing CRC32 only. Newly generated artifacts use v2 and include both CRC32 and SHA-256. V1 compatibility does not downgrade newly emitted artifacts.

## 5. ABI compatibility

The ABI major must match exactly. An artifact minor version is accepted only when it is less than or equal to the runtime's supported minor version. Unknown manifest versions and unsupported targets are rejected; the loader must never guess or silently reinterpret an artifact.

The ABI version supplied when constructing a manifest is caller-provided metadata. It is not inferred from machine code. Callers must use the ABI version that was actually used to compile the artifact.

## 6. Explicit non-goals

This implementation does not provide a shared-library loader, dynamic symbol resolution, executable-memory allocation, JIT, module lifecycle management, runtime invocation, native resource limits, sandboxing, artifact signatures, or producer authentication. The VM/Python execution path remains the supported default.
