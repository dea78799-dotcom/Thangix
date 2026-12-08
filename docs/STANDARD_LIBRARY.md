# Thangix Standard Library v0.1.0

The standard library is shipped with the Thangix interpreter. It does not require
third-party Python packages. Import a module once before using it:

```thangix
import math
print(math.sqrt(81))
```

Imports currently support the built-in modules listed below. Import aliases,
user-defined modules, and package installation are not supported yet.

## Modules

### math
- `math.pi`, `math.e`: numeric constants.
- `math.sqrt(number)`
- `math.floor(number)`, `math.ceil(number)`
- `math.abs(number)`
- `math.round(number[, digits])`
- `math.min(number, ...)`, `math.max(number, ...)`
- `math.pow(base, exponent)`

### string
- `string.upper(text)`, `string.lower(text)`, `string.trim(text)`
- `string.split(text[, separator])`
- `string.join(separator, array_of_strings)`
- `string.contains(text, part)`
- `string.starts_with(text, prefix)`, `string.ends_with(text, suffix)`
- `string.replace(text, old, new)`

String operations enforce the runtime maximum of 1,000,000 characters per result. `string.split()` is limited to 100,000 items.

### list
- `list.len(array)`
- `list.push(array, value)`: appends and returns the new length.
- `list.pop(array)`: removes and returns the last item.
- `list.sort(array)`, `list.reverse(array)`: mutate and return the array.
- `list.contains(array, value)`
- `list.index_of(array, value)`: returns -1 when absent.

Arrays and dictionaries are limited to 100,000 items. `list.push()` rejects additions that exceed this limit.
- `list.copy(array)`: returns a shallow copy.

### random
- `random.randint(minimum, maximum)`: inclusive integer bounds.
- `random.choice(array)`: chooses one item from a non-empty array.

### json
- `json.stringify(value)`
- `json.parse(text)`

JSON objects are returned as dictionaries. Their string keys can be accessed and updated
with normal dictionary indexing, including nested objects and arrays.

### time
- `time.unix()`: current Unix timestamp in seconds.
- `time.unix_ms()`: current Unix timestamp in milliseconds.
- `time.iso()`: current UTC date and time in ISO 8601 format.

### collections
- `collections.unique(array)`: returns first-occurrence unique values while preserving order.
- `collections.count(array, value)`: counts matching values.

### system
- `system.name`: host operating-system name.
- `system.version`: Python runtime version used by this interpreter.
- `system.implementation`: Python implementation name.

### io
- `io.print(value, ...)`: writes values separated by spaces.
- `io.read_line([prompt])`: reads one line of text.
- `io.read_number([prompt])`: reads an integer or finite floating-point number; rejects NaN and infinity.

### file
File operations are restricted to the `.thangix_data` directory beside the executed
source file. Paths must be relative; absolute paths and parent-directory traversal are
rejected. The API does not expose file deletion or unrestricted system access.
- `file.exists(path)`: checks whether a regular file exists.
- `file.read_text(path)`: reads UTF-8 text.
- `file.write_text(path, text)`: creates or replaces a UTF-8 text file.
- `file.append_text(path, text)`: appends UTF-8 text.

Read and write operations have a 1 MB limit per file. The file module does not create
nested directories; use file names directly inside `.thangix_data`.

### native

The `native` module is available only when an embedding host explicitly injects a
trusted `NativeBridge`. It does not load libraries or resolve symbols itself.

- `native.call(function_id, arguments)`: calls one function pre-registered by the host.

The host registration defines a fixed ABI signature and required capability for each
function ID. Supported scalar types are `i32`, `u32`, `i64`, `u64`, `f32`,
`f64`, `bool`, `string`, and `void` results; the owned `bytes` type is also
supported for immutable native buffers. Booleans are not accepted as integers.
Strings are UTF-8 and limited to 65536 bytes per argument or result. Native buffers
are immutable, own their bytes, and are limited to 1 MiB each. The combined byte-buffer
and structured-record wire inputs and output of one native call are limited to 1 MiB.
Calls are limited to 32 arguments and 100000 attempted calls per bridge instance.

- `native.buffer_from_array(byte_array)`: creates an owned buffer from integer values in the range 0–255; booleans are rejected.
- `native.buffer_length(buffer)`: returns the buffer length in bytes.
- `native.buffer_get(buffer, index)`: returns one byte at a zero-based index.
- `native.buffer_to_array(buffer)`: converts buffers of at most 100000 bytes to an integer array. For larger buffers, use `native.buffer_get()`.

The bridge copies buffers at the call boundary. Adapters receive immutable owned buffers
and must validate native output lengths before constructing a result buffer. There is no
borrowed-memory or zero-copy API. Unsupported pointers, callbacks, variadic functions,
arbitrary library paths, and arbitrary symbol lookup are not exposed.

Structured records use the host-only THXR v1 schema registry. Schemas and record signature
descriptors are registered by the trusted embedding host; Thangix source cannot create
schemas or load records directly. See [STRUCTURED_NATIVE_RECORDS_V1.md](STRUCTURED_NATIVE_RECORDS_V1.md)
for the wire format and [NATIVE_BRIDGE_RELEASE_READINESS.md](NATIVE_BRIDGE_RELEASE_READINESS.md)
for the current compatibility and release gates.

The host controls the adapter's lifetime. `NativeBridge.close()` is idempotent:
it prevents new calls and waits for calls already admitted to finish. It does not close or
destroy the adapter or any library owned by the host; the host releases those resources
after `close()` returns. A closed bridge cannot be reopened; create a new bridge with a
trusted adapter to resume native calls. Do not call `close()` from inside the adapter's
own `invoke()` method because closure waits for that invocation to return. Concurrent
call admission and closure are synchronized, but the host adapter must provide its own
thread-safety if calls can run concurrently.

A missing bridge, closed bridge, missing capability, unknown function ID, invalid
signature value, or host failure produces a structured standard-library diagnostic.
Native functions run with the authority of the trusted host process; this bridge is not
a sandbox. Only inject adapters and registrations that the embedding application
explicitly trusts.

## Errors and behavior

## Standard-library diagnostics

- `E3001`: unknown module member or function.
- `E3002`: incorrect argument count.
- `E3003`: invalid argument type.
- `E3004`: invalid value or operation, including non-finite input.
- `E3005`: standard I/O or trusted native host-bridge failure.
- `E3006`: JSON parsing or serialization failure.
- `E3007`: blocked or invalid sandboxed file path.
- `E3008`: file read/write failure.
- `E3009`: file, string, collection, or NativeBridge size/call limit exceeded.
- `E3101`: malformed or schema-invalid THXR record returned by a native adapter.

Each error includes an actionable hint and the source location of the calling Thangix statement.

Unknown modules, unknown members, invalid argument counts, and invalid argument types
raise normal Thangix runtime errors. Numeric operations reject booleans as numbers.
List operations that mutate an array modify the original array.

## Current exclusions

The standard library does not include network access, process execution, or arbitrary
host-language imports. File access is restricted to the project-local `.thangix_data`
directory and bounded text operations.
