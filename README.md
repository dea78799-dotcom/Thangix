# Thangix Programming Language

**Thangix v0.7.0** is an experimental general-purpose programming language with its own lexer, parser, AST, and tree-walk interpreter.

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

## Run a v0.8 module program

The v0.8 frontend, static type checker, local module loader, initial interpreter, Typed IR, CFG, and Three-Address Code (TAC) lowering APIs are available on the feature branch. The CLI remains opt-in:

```bash
python -m thangix --v08 examples/v08/main.thx
```

The `--v08` flag is required for v0.8. Without it, the existing v0.7 interpreter remains the default. A v0.8 program must declare a module and exactly one `entry fn main() -> void` in the entry file. Imported modules use relative `.thx` paths and explicitly exported declarations. Numeric types are `i32`, `i64`, `f32`, and `f64`; explicit conversions use calls such as `i64(42)` and `f32(3.5)`. Integer overflow is checked at runtime. The Typed IR is an immutable typed tree. CFG lowering builds validated basic blocks and explicit control-flow terminators. TAC lowering materializes nested expressions into typed temporary values and three-address operations. These are static intermediate representations; they are not executed directly. A bytecode VM and native compiler are not implemented.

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

Thangix currently uses a tree-walk interpreter implemented in Python. It is not a native compiler. The v0.7 runtime does not use the v0.8 module system. The v0.8 interpreter is an initial implementation; bytecode execution, native compilation, a debugger, and a package manager are not implemented yet.
