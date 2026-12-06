# Thangix Programming Language

**Thangix v0.8.0** is an experimental general-purpose programming language with its own lexer, parser, AST, and tree-walk interpreter.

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
- Values: integers, floats, strings, booleans, `null`, and arrays
- Arithmetic and comparison operators
- Assignment to existing variables and array elements
- Array literals, indexing, nested arrays, and element updates\n- String indexing and text processing
- Built-ins: `len()`, `push()`, `pop()`, `upper()`, `lower()`, `trim()`, `contains()`, `starts_with()`, `ends_with()`, `replace()`, `to_string()`, and `to_number()`
- Conditions: `if` / `else`
- Logical operators: `and` / `or` (short-circuit)
- Iteration: `for` / `in`
- Loop control: `break` / `continue`
- Integer sequence generation: `range()`
- Loops: `while`
- Output: `print(...)`
- Structs and objects: `struct`, fields, methods, and `self`\n- User-defined functions: `fn`
- Parameters and function calls
- Return values: `return`
- Recursion
- Lexical block scopes and closures
- Modules: named `import` / explicit `export`, relative paths, module cache, and circular-import detection
- Line comments: `//`
- Parentheses and operator precedence
- Runtime execution-step limit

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

Thangix currently uses a tree-walk interpreter implemented in Python. It is not a native compiler. Wildcard imports, module aliases, inheritance, static type checking, a debugger, and a package manager are not implemented yet.
