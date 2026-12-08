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

### web

The `web` module builds local web content for a trusted host WebView adapter. It does not start a web server or provide unrestricted network navigation.

- `web.create(title)`: creates a local web application and returns an opaque handle.
- `web.set_html(app, html)`: sets the HTML document; requires both `web.content` and `web.script` because HTML may contain executable scripts.
- `web.set_css(app, css)`: sets the page stylesheet.
- `web.set_javascript(app, source)`: sets page JavaScript; requires the separate `web.script` capability.
- `web.show(app)`: asks the host to display the page.
- `web.next_event(app)`: retrieves the next available page event, or `null`.

### gui

The `gui` module creates native host windows and controls. Actual rendering requires a platform adapter.

- `gui.create_window(title, width, height)`: creates a window and returns an opaque handle. Dimensions must be 1-4096.
- `gui.label(window, id, text)`: adds a label.
- `gui.button(window, id, label)`: adds a button.
- `gui.text_input(window, id, placeholder)`: adds a text input.
- `gui.webview(window, id, app)`: embeds a `web` application in the GUI window.
- `gui.set_text(window, id, text)`: updates a supported text control.
- `gui.set_enabled(window, id, enabled)`: enables or disables a control.
- `gui.show(window)`, `gui.close(window)`: displays or closes a window.
- `gui.next_event(window)`: retrieves an available event, or `null`.
- `gui.wait_event(window, timeout_ms)`: waits for an event for at most 30000 milliseconds.

Widget IDs are 1-64 character ASCII identifiers beginning with a letter. Events are returned as bounded JSON-compatible values. The host adapter defines the exact event fields supported by its platform.

## Host integration and permissions

The `web` and `gui` modules are available to the interpreter, but they do not create a GUI by themselves. An embedding application must supply a trusted Python `HostBridge` adapter and explicitly grant the required capabilities:

- `web.content`: create, update, show, close, and receive events from local web content.
- `web.script`: execute page JavaScript; this is separate from the content capability.
- `gui.window`: create windows and controls, display them, and receive UI events.

The bridge exposes a fixed operation allowlist, validates opaque handles and host-returned values, and rejects ungranted capabilities. It does not expose arbitrary Python imports, shell execution, filesystem access, or arbitrary host method calls.

A platform adapter is responsible for enforcing its WebView security policy: use a local origin, block untrusted navigation and remote content by default, do not inject privileged native objects into page JavaScript, and keep file access disabled unless a separately reviewed capability is introduced. A WebView is not a security sandbox by itself.

The Python interpreter currently has no built-in Android or desktop renderer. Android rendering requires a separately implemented and reviewed Kotlin/Android adapter; browser rendering requires a separately implemented Web adapter. The same Thangix API can then be used by both adapters.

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