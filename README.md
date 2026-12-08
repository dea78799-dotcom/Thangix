# Thangix Programming Language

**Thangix v0.11.0** (standard library v0.1.0) is an experimental general-purpose programming language with its own lexer, parser, AST, and tree-walk interpreter.

## Requirements

- Python 3.10 or newer
- No third-party dependencies

## Run a program

From the repository root:

```bash
python -m thangix examples/hello.thx
python -m thangix examples/functions.thx
```

Thangix source files use the `.thx` extension.

## Language features

- Variables: `let`
- Values: integers, floats, strings, booleans, `null`, arrays, and dictionaries
- Arithmetic and comparison operators
- Assignment to existing variables and array elements
- Array and dictionary literals, indexing, nested collections, and element updates
- Dictionary key iteration and direct access to objects parsed by `json.parse()`
- String indexing and text processing
- Built-ins: `len()`, `push()`, `pop()`, `upper()`, `lower()`, `trim()`, `contains()`, `starts_with()`, `ends_with()`, `replace()`, `to_string()`, and `to_number()`
- Conditions: `if` / `else`
- Logical operators: `and` / `or` (short-circuit)
- Iteration: `for` / `in`
- Loop control: `break` / `continue`
- Integer sequence generation: `range()`
- Loops: `while`
- Output: `print(...)`
- Structs and objects: `struct`, fields, methods, and `self`
- User-defined functions: `fn`
- Parameters and function calls
- Return values: `return`
- Exception handling: `try`, `catch`, and `throw`
- Recursion
- Lexical block scopes and closures
- Line comments: `//`
- Parentheses and operator precedence
- Runtime execution-step limit
- Standard modules: `math`, `string`, `list`, `random`, `json`, `time`, `collections`, `system`, `io`, and `file`

## Standard library example

```thangix
import math
import string
import list

let values = [3, 1, 2]
list.sort(values)
print(values)
print(math.sqrt(81))
print(string.upper("hello"))
```

See [docs/STANDARD_LIBRARY.md](docs/STANDARD_LIBRARY.md) for module APIs and examples. File operations are sandboxed to `.thangix_data` beside the executed source file.

## Import security

Only built-in standard modules are importable. Import targets must be bare module names
from the trusted standard-library allowlist. Thangix rejects file paths, URLs, external
module names, and unknown modules; it never searches the file system or network for
imports. User-defined `.thx` modules are not enabled in this version.

## Example

```thangix
fn factorial(n) {
    if n <= 1 {
        return 1
    }
    return n * factorial(n - 1)
}

print(factorial(5))
```

## Project layout

```text
thangix/       Lexer, parser, runtime, and command-line entry point
examples/      Example Thangix programs
tests/         Automated unit tests
.github/       GitHub Actions workflow
```

## Tests

```bash
python -m unittest discover -s tests -v
```

GitHub Actions runs the unit tests and example programs on pushes to `main` and pull requests.

## Runtime model and limitations

Thangix currently uses a tree-walk interpreter implemented in Python. It is not a native compiler. Imports are restricted to built-in standard modules documented in [docs/STANDARD_LIBRARY.md](docs/STANDARD_LIBRARY.md). User-defined modules, unrestricted file-system access, inheritance, static type checking, a debugger, and a package manager are not implemented yet.


## Diagnostics

Diagnostics v1.1.0 provides stable error codes, source locations, source-line excerpts, aligned carets, and actionable hints for lexer, parser, and runtime errors. Explicit codes can be assigned at error sites. Caret alignment accounts for tabs and wide Unicode characters. Existing exception classes and message text remain compatible with programs that embed the interpreter.

Example CLI output:

```text
error[E2001]: Undefined variable 'score'
 --> main.thx:4:7
  |
4 | print(score)
  |       ^
 hint: Declare the variable with let or check its spelling and scope.
```
