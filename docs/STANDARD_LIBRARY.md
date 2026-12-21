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


### language

The `language` module provides offline language utilities and a host-configured translation interface.

- `language.detect(text)`: returns a dictionary containing `language`, `code`, `confidence`, and `alternatives`. Detection is heuristic and best-effort; ambiguous or short text may return `Unknown`.
- `language.languages()`: returns the bundled language catalog with `code`, `name`, and `native_name`.
- `language.normalize(text[, form])`: applies Unicode NFC by default. Supported forms are `NFC`, `NFD`, `NFKC`, and `NFKD`.
- `language.locale()`: returns the detected system locale tag, language code, region code, and source.
- `language.timezone()`: returns the system IANA time-zone name when available, current UTC offset in minutes, daylight-saving status, and source.
- `language.country()`: returns a country only when a recognized region is present in the system locale. Otherwise its name and code are `null`. A locale is not proof of residence or nationality.
- `language.translate(text, target_code)`: calls a translation provider explicitly injected by the embedding Python host. The command-line interpreter has no provider configured by default and returns `E3010`; it never silently sends text over the network.

The built-in detector is offline and currently supports a bounded catalog. Its confidence is an estimate, not a guarantee. It must not be used to infer a user's country. Translation providers receive the source text, detected source code (or `None`), and target language code. Providers must be trusted host code; Thangix programs cannot import or register arbitrary Python modules. The current `language.country()` implementation only maps a recognized region in the system locale; it does not use GPS, IP geolocation, or a country provider. No concrete translation service adapter is bundled yet. A host-injected provider must enforce its own finite timeout because the synchronous interpreter cannot safely interrupt arbitrary host code.

Example:

```thangix
import language

let detected = language.detect("Xin chào thế giới")
print(detected["language"])
print(detected["code"])
print(detected["confidence"])

let current = language.locale()
print(current["tag"])

print(language.normalize("é", "NFC"))
```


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

### gui (optional host module)

The `gui` module is available when an embedding host constructs
`Interpreter(gui_provider=provider)` with a trusted `GUIProvider`, or when the CLI is
started with `--gui` to opt into the Tkinter desktop adapter. Without a provider, GUI
calls return `E3016`. Thangix source code cannot import or construct Python GUI toolkits.

- `gui.window(title, width, height)`: creates a window and returns an opaque handle.
- `gui.label(window, text)`: adds a text label.
- `gui.button(window, text, handler)`: adds a button and registers a declared
  zero-argument function passed by name.
- `gui.show(window)`: displays the window.
- `gui.close(window)`: closes the window and invalidates its handles.
- `gui.run(window)`: blocks while the provider pumps events; returns when the provider
  reports that the window has closed. Callbacks execute serially on the interpreter thread.

Limits: 8 windows per interpreter, 128 widgets per window, dimensions from 100 to 4096,
window titles up to 128 characters, widget text up to 4096 characters, and at most 256
events per provider batch. Each dispatched event consumes one interpreter execution step.

The abstract provider, fake-provider tests, and optional Tkinter desktop adapter are implemented. Run `python -m thangix --gui path/to/program.thx` on a graphical desktop. Tkinter may be omitted from some Python distributions; a display server is required. Automated CI tests use a fake toolkit and do not verify real display rendering. Android and Termux adapters are not included.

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
- `E3010`: translation provider is not configured.
- `E3011`: translation provider timed out or is unavailable.
- `E3012`: translation provider returned an invalid or oversized response.
- `E3013`: requested translation language is unsupported.
- `E3014`: invalid language tag or Unicode normalization option.
- `E3016`: GUI provider is not configured or the desktop toolkit/display is unavailable.
- `E3017`: invalid, stale, or foreign GUI handle.
- `E3018`: invalid GUI arguments or resource limit.
- `E3019`: GUI provider operation failed.
- `E3020`: invalid GUI event handler or callback.

Each error includes an actionable hint and the source location of the calling Thangix statement.

Unknown modules, unknown members, invalid argument counts, and invalid argument types
raise normal Thangix runtime errors. Numeric operations reject booleans as numbers.
List operations that mutate an array modify the original array.

## Current exclusions

The standard library does not include network access, process execution, or arbitrary
host-language imports. File access is restricted to the project-local `.thangix_data`
directory and bounded text operations.
