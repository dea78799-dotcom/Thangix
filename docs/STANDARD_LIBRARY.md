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

### device

The `device` module captures a read-only snapshot of host hardware when imported.
The snapshot's scalar members cannot be reassigned through the Thangix language.
Importing `device` again creates a new snapshot; a previously stored module reference
continues to expose its original snapshot. A new runtime also captures a fresh snapshot.
The module does not require third-party packages and does not execute shell commands.

- `device.type`: detected form factor; may be `android_phone_or_tablet`,
  `laptop`, `desktop`, or an explicit unknown/ambiguous category.
- `device.model`, `device.manufacturer`: model and vendor when exposed by the OS.
- `device.os_name`, `device.os_version`, `device.architecture`.
- `device.cpu_name`, `device.cpu_cores`: processor label and logical CPU count.
- `device.ram_total_bytes`, `device.ram_available_bytes`,
  `device.ram_used_bytes`, `device.ram_total_gib`, `device.ram_available_gib`.
- `device.gpu_name`: GPU model/driver label when exposed through supported system files.
- `device.storage_path`, `device.storage_total_bytes`,
  `device.storage_free_bytes`, `device.storage_used_bytes`,
  `device.storage_total_gib`, `device.storage_free_gib`.

Unavailable numeric measurements are `null`; unavailable text values use
`unknown`. On Android, public system properties are read through the native
system-property API and RAM is read from `/proc/meminfo`. ARM CPU implementer/part
identifiers are decoded only when a known mapping is available. If Android exposes
only the generic `mali` EGL stack property and no GPU sysfs model, the GPU label
reports the Mali family while explicitly marking the exact model unavailable.
RAM and GPU availability vary by platform and permissions. `ram_available_bytes`
uses the operating system's available-memory estimate where provided; on Linux systems
without `MemAvailable`, Thangix falls back to `MemFree + Buffers + Cached`, which is
an approximation. `ram_used_bytes` is calculated as total system RAM minus available
system RAM; it is not the memory consumed by the Thangix process.
On Android, the type identifies an Android phone/tablet family but does not distinguish
phones from tablets. On macOS, MacBook models are identified as laptops when the system
model is available; some Mac systems may remain ambiguous. Storage describes the
filesystem containing the Thangix runtime's home directory, not necessarily all
physical storage partitions. CPU core count is the logical processor count, not the
number of physical cores.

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

## Errors and behavior

## Standard-library diagnostics

- `E3001`: unknown module member or function.
- `E3002`: incorrect argument count.
- `E3003`: invalid argument type.
- `E3004`: invalid value or operation, including non-finite input.
- `E3005`: standard input/output failure.
- `E3006`: JSON parsing or serialization failure.
- `E3007`: blocked or invalid sandboxed file path.
- `E3008`: file read/write failure.
- `E3009`: file, string, or collection size limit exceeded.

Each error includes an actionable hint and the source location of the calling Thangix statement.

Unknown modules, unknown members, invalid argument counts, and invalid argument types
raise normal Thangix runtime errors. Numeric operations reject booleans as numbers.
List operations that mutate an array modify the original array.

## Current exclusions

The standard library does not include network access, process execution, or arbitrary
host-language imports. File access is restricted to the project-local `.thangix_data`
directory and bounded text operations.
