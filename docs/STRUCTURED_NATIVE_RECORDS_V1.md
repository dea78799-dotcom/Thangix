# Structured Native Records — Phase H Design

Status: THXR v1 design baseline. The pure codec is implemented in the dependent Phase I branch; host registry and NativeBridge integration are implemented in this Phase J branch. These changes remain in unmerged pull requests.

## 1. Purpose and boundary

Define a deterministic, bounded, versioned wire format for exchanging named structured values between Thangix and trusted host adapters. The format is independent of C struct padding, compiler ABI, CPU alignment, and host-language object layout.

The existing scalar ABI and immutable owned `NativeBuffer` ABI remain unchanged. Structured records, if approved for implementation, are passed as owned encoded bytes through the existing bounded byte-buffer boundary. Thangix source never receives pointers, native object addresses, borrowed memory, or direct access to a host struct.

This is not a production native loader. The trusted embedding host continues to own native library loading, symbol binding, schema registration, capabilities, and ABI conversion.

## 2. V1 design decisions

- Wire format name: THXR (Thangix Record).
- Wire format version: major 1, minor 0.
- Byte order: little-endian for all multibyte integers and IEEE-754 bit patterns.
- Record schema: fixed, host-registered field list with deterministic field order.
- Schema identity: host-assigned unsigned 32-bit schema ID plus unsigned 16-bit schema version.
- Records are immutable values at the language boundary.
- Maximum encoded record size: 1 MiB, including the 20-byte header.
- Maximum fields per schema: 64.
- Maximum UTF-8 string field: 65,536 bytes.
- Maximum byte field: bounded by the record size and aggregate native-call budget.
- Maximum aggregate encoded record input plus output per native call: 1 MiB, shared with the existing NativeBridge byte budget.
- No implicit numeric conversions, nullable values, nested records, dynamic arrays, maps, unions, pointers, or host object references in V1.

## 3. Exact wire layout

Every record is exactly one header followed by one payload. There is no alignment padding and no trailing data.

### 3.1 Header (20 bytes)

| Offset | Width | Field | Encoding |
|---:|---:|---|---|
| 0 | 4 | Magic | ASCII bytes `THXR` |
| 4 | 2 | Format major | unsigned little-endian; exactly 1 |
| 6 | 2 | Format minor | unsigned little-endian; exactly 0 for V1 |
| 8 | 4 | Schema ID | unsigned little-endian |
| 12 | 2 | Schema version | unsigned little-endian; nonzero |
| 14 | 2 | Field count | unsigned little-endian; 1–64 |
| 16 | 4 | Payload length | unsigned little-endian |

The total encoded length must equal `20 + payload_length`. The total must not exceed 1 MiB. The decoder validates the header and all declared limits before allocating field values or invoking a native adapter.

Unknown format major/minor versions are rejected. V1 does not define forward-compatible interpretation of unknown header fields; future format changes require an explicit version.

### 3.2 Payload

Fields are serialized consecutively in the exact order declared by the registered schema. The payload contains no field names and no per-field type tags; the trusted schema supplies both. This avoids duplicate metadata and makes field order unambiguous.

| Schema field type | Payload representation |
|---|---|
| `i32` | 4-byte two's-complement little-endian |
| `u32` | 4-byte unsigned little-endian |
| `i64` | 8-byte two's-complement little-endian |
| `u64` | 8-byte unsigned little-endian |
| `f32` | IEEE-754 binary32 little-endian |
| `f64` | IEEE-754 binary64 little-endian |
| `bool` | exactly one byte: `00` false or `01` true |
| `string` | 4-byte unsigned byte length, then strict UTF-8 bytes |
| `bytes` | 4-byte unsigned byte length, then raw bytes |

All integer values must be within their declared range. Booleans are not integers. Floating-point NaN and infinities are rejected. Negative zero is normalized to positive zero when encoding; decoders reject negative-zero encodings to keep V1 canonical. Strings must be valid UTF-8; malformed, overlong, and surrogate encodings are rejected. A string length is a byte count, not a character count.

Length prefixes are validated against the remaining payload and the field-specific limit before copying or decoding. A field cannot read beyond the record boundary.

### 3.3 Canonical encoding

For a given schema ID/version and logical value, V1 has exactly one valid byte representation:
- schema field order is fixed;
- integers use fixed widths and little-endian representation;
- booleans use only 0 or 1;
- floating-point values are finite and negative zero is normalized;
- strings use strict UTF-8 without normalization or implicit trimming;
- variable-length fields use the shortest and only permitted 32-bit length prefix;
- there is no padding, optional omission, duplicate field, or trailing byte.

The codec does not silently coerce values. A type mismatch or out-of-range value is a structured error.

## 4. Host schema registry

Schemas are registered only by the trusted embedding host. A schema definition contains:
- a nonzero 32-bit schema ID;
- a nonzero 16-bit schema version;
- a stable schema name for diagnostics and documentation;
- between 1 and 64 uniquely named fields;
- each field's fixed type and, for strings/bytes, a maximum length;
- the required capability for operations using the schema.

The registry rejects duplicate IDs, duplicate field names, unsupported types, invalid limits, and conflicting registrations. A schema ID/version maps to exactly one immutable definition for the lifetime of a bridge. Thangix source cannot register, replace, enumerate arbitrary host schemas, or grant capabilities.

Schema changes create a new schema version. V1 does not infer migrations. The host must explicitly register and select the exact version expected by a native function. A function signature identifies its expected schema ID and version for every record argument/result.

## 5. Ownership and call lifecycle

- A language-visible record owns its canonical encoded bytes.
- Encoding creates a new bounded owned buffer; decoding validates the entire record before exposing any field value.
- Native adapters receive only host-managed temporary data valid for the duration of the registered call.
- Native code must not retain temporary views after returning.
- Native results are length-checked, copied into owned storage, then fully decoded and validated before becoming a language-visible record.
- The adapter must validate native output lengths before constructing a `NativeBuffer`.
- Bridge closure continues to reject new calls and wait for admitted calls; host-owned libraries and adapters are released by the host after closure.

The implementation must not introduce zero-copy or borrowed-buffer shortcuts.

## 6. Decoder rejection rules

Reject the entire record, without returning partial fields, for any of the following:
- input shorter than 20 bytes or larger than 1 MiB;
- incorrect magic;
- unsupported format version;
- zero or unknown schema ID/version;
- field count inconsistent with the registered schema;
- payload length inconsistent with actual input length;
- payload shorter or longer than the exact schema encoding;
- integer overflow, invalid boolean byte, non-finite float, or negative-zero float encoding;
- malformed UTF-8, string length above schema limit, or invalid byte-field length;
- truncated length prefix or field value;
- trailing bytes, unknown schema, or unsupported field type.

All checks happen before exposing decoded values. Error diagnostics must identify the record/schema/field context without echoing large or sensitive payload contents.

## 7. Resource accounting

The codec must account for encoded and decoded memory before allocation:
- one encoded record is at most 1 MiB;
- aggregate encoded record inputs plus outputs in one native call are at most 1 MiB, sharing the existing NativeBridge call budget rather than creating a second independent allowance;
- no field can exceed its schema-specific bound or the enclosing payload;
- at most 64 fields are decoded per record;
- all intermediate copies count against the same call budget or a separately documented strict bound;
- rejection occurs before adapter invocation when input budgets are exceeded.

The implementation review must confirm that validation does not allocate based on an unchecked length prefix.

## 8. Example (illustrative schema, not a language feature)

A host may register schema ID 7, version 1, with fields in this exact order:
1. `temperature_c: f32`
2. `sensor_id: u32`
3. `active: bool`
4. `label: string` (maximum 128 UTF-8 bytes)

The payload is exactly: 4 bytes of temperature, 4 bytes of sensor ID, 1 byte of boolean, then a 4-byte string length and that many UTF-8 bytes. The 20-byte header declares schema ID 7, schema version 1, field count 4, and the exact payload byte length. No C compiler struct layout is involved.

## 9. Security invariants

- No pointer, address, memoryview, borrowed lifetime, or arbitrary memory access is exposed to Thangix source.
- No dynamic library loading, arbitrary symbol lookup, JNI, callbacks, variadic functions, or raw C struct layout is added.
- Capabilities are checked on every native call.
- Host registrations are the sole authority for schema and function selection.
- Lengths and limits are validated before allocation, copying, decoding, or native invocation.
- Native code runs with the trusted host process's authority; the bridge and schema format are not a sandbox.
- Existing import restrictions, file sandbox, rollback behavior, and interpreter resource limits remain unchanged.

## 10. Implementation gates

Do not implement runtime support until:
1. The wire layout and canonical encoding are reviewed and frozen.
2. The schema registry and function-signature integration are specified at the host API boundary.
3. Error codes and source-location behavior are defined.
4. Memory accounting is proven against the existing 1 MiB aggregate call budget.
5. Cross-platform Python codec tests cover every type, boundaries, malformed lengths, version/schema mismatches, and trailing bytes.
6. Controlled C and Rust fixtures verify the exact same encoded bytes and reject malformed input.
7. Security review confirms no new pointer or arbitrary host capability reaches Thangix source.
8. Full CI passes on the exact implementation commit.

## 11. Phase separation

Phase I implements only the pure codec and immutable record representation behind internal APIs, with no new Thangix source syntax and no native calls. Phase J may add host schema registration and capability-gated NativeBridge integration only after independent codec validation. This separation keeps serialization correctness independently reviewable.


## 12. Phase I implementation status

Phase I is implemented as an internal, pure-Python codec in `thangix/native_records.py`:
- `RecordField` and `RecordSchema` are immutable descriptors. They validate schema IDs, versions, field identifiers, unique field names, field types, field counts, and variable-field limits.
- `encode_record(schema, values)` emits a canonical THXR v1 record as an owned `NativeBuffer`.
- `decode_record(schema, encoded)` validates the complete header and payload before returning an immutable `NativeRecord`; malformed records never produce partial values.
- Integer widths, exact booleans, finite IEEE-754 values, canonical positive zero, strict UTF-8, byte-counted lengths, exact payload size, and trailing-data rejection are enforced.
- The encoder writes into one bounded staging buffer and then copies into the existing owned buffer. It checks string character count before UTF-8 encoding and checks byte lengths before appending. The decoder checks the 1 MiB record ceiling and schema-specific length prefixes before slicing or decoding fields.
- Codec failures use internal `NativeRecordError` diagnostics (code `E3101`). These are not yet exposed as Thangix source diagnostics.

Phase I does not add a schema registry, native function signatures, capability handling, source syntax, imports, or native calls. The codec accepts only an explicitly supplied immutable schema descriptor. Phase J must connect schemas to the trusted host registry and NativeBridge while preserving the shared 1 MiB aggregate input-plus-output call budget.

The implementation is covered by `tests/test_native_records.py`, including all nine field types, integer boundaries, float canonicalization, strict UTF-8, schema validation, malformed headers and payloads, truncation, trailing bytes, and exact/over-limit record sizes. CI results must be recorded against the exact implementation commit before this phase is considered verified.


## 13. Phase J host registry and NativeBridge integration

Phase J adds a host-only immutable registry and schema-bound NativeBridge signatures:
- `RecordSchemaRegistry` stores immutable `(schema_id, version) -> RecordSchema` entries. Duplicate pairs and unknown versions are rejected. Registration is supplied at bridge construction; there is no runtime mutation API.
- `NativeRecordType(schema_id, version)` is a trusted host-side signature descriptor. A native function may use it for an argument or result in place of a scalar ABI type.
- The bridge resolves every record signature against the supplied registry at construction. A record signature without a matching registered schema is rejected before the bridge can be used.
- Host callers pass a decoded immutable `NativeRecord`. The bridge verifies that it is bound to the exact registered schema object, then encodes it to an owned `NativeBuffer` for the adapter.
- For record results, the adapter must return an owned `NativeBuffer`. The bridge validates the aggregate budget and fully decodes the buffer against the exact registered schema before returning a `NativeRecord`.
- Record codec failures are normalized as `NativeBridgeError` with the codec's `E3101` code. Existing bridge capability, call-count, lifecycle, and adapter-failure checks remain in force.

### Resource accounting and trust boundary

- The bridge preflights all record and bytes input sizes before encoding records or copying byte buffers. The input aggregate cannot exceed 1 MiB.
- Record output size is added to the already admitted input size before decoding. Input plus output cannot exceed 1 MiB.
- Each record is independently limited to 1 MiB and 64 fields; field and UTF-8 bounds are checked by the codec.
- The 1 MiB accounting is a wire-payload budget, not a claim that Python object overhead is exactly 1 MiB. Decoded Python values are additionally bounded by the record's 1 MiB wire size, 64-field maximum, and per-field limits. No unbounded allocation is driven by an unchecked length prefix.
- The adapter receives only immutable owned buffers, never a `NativeRecord`, pointer, memoryview, or borrowed reference.
- The registry and signature descriptors are host APIs only. Thangix source syntax, imports, runtime values, and standard-library APIs are unchanged; source programs cannot construct, register, enumerate, or pass structured records through this phase.

Phase J does not add native loading, symbol lookup, JNI, callbacks, pointers, zero-copy, dynamic schemas, schema migrations, or platform-specific adapters. C/Rust fixture verification of record bytes remains a separate follow-up gate.

- Regression coverage is in `tests/test_native_bridge.py`: exact schema lookup, immutable registry, missing registry/version, host-side record round-trip, wrong-schema rejection before adapter invocation, malformed output rejection, and aggregate input/output preflight.


## 14. Phase L NativeBridge stability audit

Phase L adds regression coverage for the shared resource and lifecycle invariants across
mixed ABI types:
- record plus bytes inputs are preflighted together before adapter invocation;
- record input plus bytes output share the same 1 MiB aggregate budget;
- bytes input plus record output share the same 1 MiB aggregate budget;
- non-contiguous memoryviews are copied into independent immutable NativeBuffers;
- adapter exceptions release the active-call slot so bridge closure can complete.

These are regression tests only. They do not expand the Thangix source API, native ABI
types, loader surface, or host capability set. The exact CI commit and platform results
must be recorded in the Phase L pull request before the audit is marked complete. The tests are intentionally limited to host-side regression behavior and do not authorize additional native capabilities.
