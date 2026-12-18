# Thangix Standard Library v0.4.0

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
- `system.platform`: Python platform identifier (for example, `linux` or `win32`).
- `system.architecture`: host machine architecture (for example, `aarch64` or `x86_64`); returns `unknown` if unavailable.
- `system.version`: Python runtime version used by this interpreter.
- `system.implementation`: Python implementation name.

### network
- `network.hostname()`: returns the operating-system host name.
- `network.interfaces()`: returns the interface names exposed by the host platform.
- `network.local_ip()`: returns the route-selected local IPv4 address.

`network.local_ip()` uses a UDP socket to ask the operating system which local
address would be used for a route. It does not send application data to the probe
address. The result is not guaranteed to belong to Wi-Fi: it may belong to Ethernet,
a VPN, or another active route. Wi-Fi-specific address discovery requires a
platform-specific integration and is not provided by this portable API. If no IPv4
route is available, the function raises diagnostic `E3010`.

### device
- `device.name()`: operating-system host name.
- `device.device_type()`: `mobile` when the Python runtime exposes Android API-level metadata; `desktop` for Windows and macOS; Linux is `unknown` unless the runtime positively identifies Android.
- `device.os_name()`, `device.os_version()`: host operating-system name and release.
- `device.cpu_architecture()`, `device.cpu_count()`: processor architecture and logical CPU count.
- `device.ram_total()`: physical memory in bytes when the host exposes portable `sysconf` values; otherwise `null`.
- `device.storage_total()`: total bytes on the filesystem containing the current working directory; otherwise `null`.
- `device.manufacturer()`, `device.model()`, `device.manufacture_date()`: return `null` because the portable Python runtime has no reliable cross-platform source for these hardware identity fields.

Hardware identity and manufacture date are not guessed. Android, Windows, Linux, and macOS may expose additional vendor-specific metadata through separate platform integrations in a future version. RAM and storage values are byte counts, not formatted GB values.

### io
- `io.print(value, ...)`: writes values separated by spaces.
- `io.read_line([prompt])`: reads one line of text.
- `io.read_number([prompt])`: reads an integer or finite floating-point number; rejects NaN and infinity.

### file
File operations are restricted to the `.thangix_data` directory beside the executed
source file. Paths must be relative and remain inside that directory; absolute paths,
parent-directory traversal, symbolic links, and Windows reparse points are rejected.
Existing nested directories are supported but are not created automatically. The API
does not expose file deletion or unrestricted system access.

The implementation opens the sandbox directory and file through OS handles rather than
validating a path and reopening it later. POSIX uses descriptor-relative opens with
`O_NOFOLLOW`; Windows opens reparse points explicitly, checks the opened handle, and
verifies its resolved path remains under the sandbox directory before exposing it for
file I/O. Platforms without the required secure primitives fail closed.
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
- `E3010`: network or host interface information is unavailable.
- Device metadata functions return `null` when the host does not expose a reliable value; this is not an error.

Each error includes an actionable hint and the source location of the calling Thangix statement.

Unknown modules, unknown members, invalid argument counts, and invalid argument types
raise normal Thangix runtime errors. Numeric operations reject booleans as numbers.
List operations that mutate an array modify the original array.

## Current exclusions

The standard library provides limited read-only network metadata; it does not provide
network requests, packet access, process execution, or arbitrary host-language imports. File access is restricted to the project-local `.thangix_data`
directory and bounded text operations.
