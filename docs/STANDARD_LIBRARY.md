# Thangix 1.4.0 Standard Library

The standard library is shipped with the Thangix interpreter. It does not require
third-party Python packages. Import a module once before using it:

```thangix
import math
print(math.sqrt(81))
```

Imports currently support the built-in modules listed below. Import aliases,
user-defined modules, and package installation are not supported yet.

The combined `regex`, `path`, and `csv` example is available at
[`examples/stdlib_extended.thx`](../examples/stdlib_extended.thx).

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

### regex

The \`regex\` module provides bounded regular-expression operations:
- \`regex.is_match(pattern, text)\`: returns whether any match exists.
- \`regex.search(pattern, text)\`: returns \`null\` or a dictionary containing \`match\`, \`start\`, \`end\`, and captured \`groups\`.
- \`regex.find_all(pattern, text)\`: returns all full matched strings.
- \`regex.replace(pattern, text, replacement[, count])\`: replaces matches; zero count means all matches.

To constrain worst-case matching time, patterns are limited to 256 characters and input
text to 2048 characters. Only one quantifier is allowed, and it cannot be applied to a
group. Backreferences, lookarounds, and special groups are not supported. These are
intentional compatibility limits, not full Python regular-expression compatibility.
Invalid patterns raise \`E3004\`; argument type/count errors use \`E3003\`/\`E3002\`;
resource-limit violations use \`E3009\`.

### path

Portable, lexical path helpers use forward-slash separators on every platform.
They manipulate strings only and do not access the filesystem:
- `path.join(part, ...)`: joins 1–16 path parts and normalizes separators and dot segments.
- `path.basename(path)`, `path.dirname(path)`
- `path.extname(path)`: returns the final extension including its leading dot; dotfiles have no extension.
- `path.normalize(path)`: collapses repeated separators and dot segments.
- `path.is_absolute(path)`: checks for a leading slash.

Path results are limited to 4096 characters. These helpers are not a security boundary:
`path.normalize("../outside")` may still contain parent traversal. The `file` module
independently validates every path and confines file access to `.thangix_data`.

### csv

- `csv.parse(text[, delimiter])`: parses CSV text into an array of rows; every cell is a string.
- `csv.stringify(rows[, delimiter])`: serializes an array of rows containing only strings.
- The optional delimiter must be exactly one non-newline character. The default is a comma.
- Parsing and serialization support quoted delimiters, escaped quotes, and embedded newlines.

CSV input and output are limited to 1,000,000 characters and 100,000 total cells.
Malformed CSV raises `E3006`; invalid delimiters raise `E3004`; type errors raise
`E3003`; resource-limit violations raise `E3009`. CSV values are data only; the module
does not evaluate spreadsheet formulas or execute imported content.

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
- `E3006`: JSON or CSV parsing/serialization failure.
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
