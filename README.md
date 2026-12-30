<p align="center">
  <img src="docs/assets/1000069058.png" width="160" alt="Thangix logo">
</p>

<h1 align="center">Thangix Programming Language</h1>

**Official website:** https://thangix.webflow.io  
**Library Hub:** https://thangix.webflow.io/libraries  
**Source code:** https://github.com/dea78799-dotcom/Thangix

**Thangix v1.4.0** (standard library v0.1.0) is an experimental general-purpose programming language with its own lexer, parser, AST, and tree-walk interpreter.

## Requirements

- Python 3.10 or newer
- No third-party dependencies

## Run a program

From the repository root:

```bash
python -m thangix examples/hello.thx
python -m thangix examples/functions.thx
python -m thangix --version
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
- Frontend resource limits: 5 MB source files, 500,000 tokens, and 100,000 parsed statements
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

Only built-in standard modules are importable. Import targets must be bare module names from the trusted standard-library allowlist. Thangix rejects file paths, URLs, external module names, and unknown modules; it never searches the file system or network for imports. User-defined `.thx` modules are not enabled in this version.

## Diagnostic code families

| Code | Meaning |
|---|---|
| E0001–E0003 | Lexer errors: invalid character, unterminated string, invalid escape |
| E0004–E0007 | Lexer resource limits: numeric literal digits, string length, source size, token count |
| E0101–E0114 | Parser errors: unsafe imports, syntax expectations, duplicate declarations, invalid assignment |
| E0105 | Parser statement-count limit |
| E2001 | Undefined variable or non-callable identifier |
| E2002 | Invalid type or value for an operation |
| E2003 | Division or modulo by zero |
| E2004 | Invalid collection access or empty collection operation |
| E2005 | Incorrect argument count |
| E2006 | Unknown standard module |
| E2007 | Execution resource limit exceeded |
| E2008 | Undefined struct property or method |
| E2009 | Invalid control-flow context |
| E2010 | Uncaught thrown value |
| E2099 | Unsupported internal syntax node |
| E3001 | Unknown standard-library module member or function |
| E3002 | Standard-library argument count mismatch |
| E3003 | Standard-library argument type mismatch |
| E3004 | Invalid standard-library value or operation |
| E3005 | Standard input/output failure |
| E3006 | JSON parsing or serialization failure |
| E3007 | Blocked or invalid sandboxed file path |
| E3008 | File read/write failure |
| E3009 | Standard-library file or collection size limit exceeded |
| E3099 | Unclassified standard-library failure |
| E4001 | Source file not found |
| E4002 | Source file access denied |
| E4003 | Source file could not be read or resolved |
| E4004 | Source file is not valid UTF-8 |
| E4005 | Invalid source file extension |
| E4006 | Source file exceeds the input-size limit |
| E5001–E5003 | Semantic Core errors: undefined names, invalid control-flow context, unknown modules |
| E5099 | Unsupported Semantic Core node |
| E5101–E5105 | Type analysis errors: incompatible operations, invalid indexes, call contracts, and members |
| E5198 | Type analysis recursion limit exceeded |
| E5199 | Unsupported TypeChecker node |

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

## Command-line interface

Use `python -m thangix path/to/program.thx` to execute a source file. Run `python -m thangix --version` to print the installed version. CLI source-loading failures use the same diagnostic formatter as lexer, parser, runtime, and standard-library failures.

## Tests

```bash
python -m unittest discover -s tests -v
```

GitHub Actions runs the unit tests and example programs on pushes to `main` and `feature/**` branches when source, test, example, or workflow files change, and on pull requests targeting `main`.

See [docs/ENGINEERING_WORKFLOW.md](docs/ENGINEERING_WORKFLOW.md) for the default change-review, verification, performance-testing, and pull-request process. It minimizes repeated device-side testing while preserving CI and security checks.

## Runtime model and limitations

Thangix currently uses a tree-walk interpreter implemented in Python; it is not a native compiler. The `thangix check program.thx` command runs Semantic Core and the conservative Type System v1 without executing the program. Static analysis does not prove runtime correctness, and dynamic or uncertain values remain permissive. Imports are restricted to built-in standard modules documented in [docs/STANDARD_LIBRARY.md](docs/STANDARD_LIBRARY.md). User-defined modules, unrestricted file-system access, inheritance, a debugger, and a package manager are not implemented yet.

## Diagnostics

The v1.3.0 diagnostic system assigns explicit stable codes at lexer failures, key parser validation points, and core runtime failures such as undefined variables, division by zero, invalid indexes, argument-count mismatches, and execution limits. Parser token expectations use a stable syntax code, with dedicated codes for unsafe imports and duplicate declarations. Runtime errors now assign stable codes at their producer sites, including invalid control flow, missing struct members, missing dictionary keys, and unsupported internal nodes. Legacy classification remains as a compatibility fallback for older integrations. Source excerpts are guarded against invalid line and column values. CLI carets align with tabs, combining marks, and East Asian wide characters. The diagnostic code families are lexer `E0001–E0003`, parser `E0101–E0114`, and runtime `E2001–E2010` plus `E2099`, standard-library `E3001–E3009` plus `E3099`, and CLI source-loading errors `E4001–E4005`. Standard-library diagnostics preserve stable codes, actionable hints, and source locations when propagated through the interpreter. Uncaught runtime errors also include a language-level call stack with function and struct-method call sites; caught errors do not leak stack frames into later failures. Uncaught `throw` diagnostics preserve the original throw location. Undefined identifiers, built-in function calls, and struct properties or methods can include a conservative typo suggestion when one unambiguous visible name is sufficiently close. Existing exception classes and message text remain compatible with programs that embed the interpreter.

Example CLI output:

```text
error[E2001]: Undefined variable 'score'
 --> main.thx:4:7
  |
4 | print(score)
  |       ^
 hint: Declare the variable with let or check its spelling and scope.
```
