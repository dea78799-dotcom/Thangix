# Thangix Programming Language

**Thangix v0.1.0** is an experimental general-purpose language with its own lexer, parser, AST, and interpreter.

## Requirements

- Python 3.10 or newer
- No third-party dependencies

## Run a program

From the repository root:

```bash
python -m thangix examples/hello.thx
```

Thangix source files use the `.thx` extension.

## Language features in v0.1.0

- Variables: `let`
- Values: integers, floats, strings, booleans, and `null`
- Arithmetic: `+`, `-`, `*`, `/`, `%`
- Comparisons: `==`, `!=`, `<`, `<=`, `>`, `>=`
- Assignment to existing variables
- Conditions: `if` / `else`
- Loops: `while`
- Output: `print(...)`
- Line comments: `//`
- Parentheses and operator precedence
- Runtime execution-step limit

## Example

```thangix
let name = "Thangix"
print("Hello from " + name)

let count = 1
while count <= 3 {
    print(count)
    count = count + 1
}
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

GitHub Actions runs the unit tests and example program on pushes to `main` and pull requests.

## Current limitations

v0.1.0 is an interpreter, not a native compiler. User-defined functions, collections, imports, lexical block scope, static type checking, a debugger, and a package manager are not implemented yet. These are candidates for later releases.
