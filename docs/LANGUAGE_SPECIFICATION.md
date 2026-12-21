# Thangix Language Specification — v1.4.0

This document describes the currently implemented language surface in Thangix v1.4.0.

## Source format

- UTF-8 text files with the `.thx` extension.
- Statements are separated by a newline or semicolon.
- `//` starts a line comment.
- Braces delimit blocks.

## Values

- Integer: `42`
- Float: `3.14`
- String: `"hello"`
- Boolean: `true`, `false`
- Null: `null`
- Array: `[1, 2, 3]` (arrays can contain values of different types)
- Dictionary: `{"name": "Ada", "age": 12}` (string keys and values of any supported type)

String escapes supported: `\n`, `\t`, `\"`, and `\\`.

## Variables

```thangix
let score = 100
score = score + 5
print(score)
```

A variable must exist before assignment. A `let` declaration creates a binding in the current scope. Blocks introduce lexical scopes. Assignment updates the nearest enclosing binding with that name.

## Expressions

Operators, from lower to higher precedence:

1. `==`, `!=`, `<`, `<=`, `>`, `>=`
2. `+`, `-`
3. `*`, `/`, `%`
4. Unary `-`, `!`

Parentheses can group expressions. Addition supports two numbers or two strings. Arithmetic operators require numbers. Division and modulo by zero raise runtime errors.

## Strings

Strings support concatenation with `+` and zero-based read-only indexing such as `"Thangix"[0]`. Indexes must be non-negative integers and out-of-range access raises a runtime error. Strings are immutable; indexed assignment is not supported.

String built-ins:
- `upper(string)`, `lower(string)`, `trim(string)`
- `contains(string, part)`, `starts_with(string, prefix)`, `ends_with(string, suffix)`
- `replace(string, old, new)`; the search string cannot be empty
- `to_string(value)` converts supported values to their display representation
- `to_number(value)` accepts numbers or numeric strings; invalid strings raise a runtime error

## Arrays

```thangix
let values = [10, 20, 30]
print(values[0])
values[1] = 99
print(values[1])
let matrix = [[1, 2], [3, 4]]
print(matrix[1][0])
```

- Array indexes are zero-based.
- Empty arrays use `[]`; trailing commas are accepted.
- Nested arrays are supported.
- Array elements can be reassigned.
- Indexes must be integers; negative indexes are not supported.
- Access outside the array bounds raises a runtime error.
- Indexing a non-array raises a runtime error.

## Dictionaries

Dictionaries store values under string keys. Keys must be string literals when creating
a dictionary; an existing dictionary can be read or updated with a string expression
inside square brackets.

```thangix
let user = {"name": "Ada", "scores": [10, 9]}
print(user["name"])
user["active"] = true
print(user["active"])
print(len(user))
```

- Empty dictionaries use `{}`; trailing commas are accepted.
- Values can include arrays, dictionaries, and other supported values.
- Dictionary keys must be strings; numeric and other key types raise runtime errors.
- Reading a missing key raises a runtime error.
- Assigning a missing key creates it; assigning an existing key replaces its value.
- `for key in dictionary` iterates over keys in insertion order.
- `len(dictionary)` returns the number of key-value pairs.
- Dictionary values are mutable; dictionaries returned by `json.parse()` support the same indexing.

## Conditions and loops

```thangix
if score >= 100 {
    print("passed")
} else {
    print("keep learning")
}

let i = 0
while i < 3 {
    print(i)
    i = i + 1
}
```

Only `false`, `null`, numeric zero, and the empty string are false-like. Other values are true-like.

Logical operators `and` and `or` return booleans and short-circuit: the right operand is evaluated only when needed.

## Iteration

```thangix
for item in [10, 20, 30] {
    print(item)
}

for i in range(1, 6, 2) {
    print(i)
}

let count = 0
while count < 5 {
    count = count + 1
    if count == 2 {
        continue
    }
    if count == 4 {
        break
    }
    print(count)
}
```

- `for name in iterable` iterates over arrays and strings; dictionary iteration yields keys.
- `break` exits the nearest loop.
- `continue` skips to the next iteration of the nearest loop.
- Using `break` or `continue` outside a loop raises a runtime error.
- A function call does not inherit the caller's loop control context.

## Exception handling

Runtime errors and explicitly thrown values can be handled with `try`, `catch`,
and `throw`.

```thangix
fn load_score() {
    throw "score unavailable"
}

try {
    let score = load_score()
    print(score)
} catch (error) {
    print("Could not load score: " + error)
}

try {
    print(missing_value)
} catch (error) {
    print("Runtime error: " + error)
}
```

- Syntax: `try { ... } catch (name) { ... }`; the catch variable is required.
- `throw expression` throws any supported Thangix value.
- The catch variable receives the original value for an explicit `throw`.
- A caught runtime error is provided as a string containing its error message.
- The catch variable exists only inside the catch block.
- Exceptions propagate through function calls and nested blocks until a matching `catch` handles them.
- `return`, `break`, and `continue` are control-flow signals and are not caught.
- An uncaught thrown value becomes a runtime error at the program boundary.
- Lexer and parser errors occur before execution and cannot be caught by a Thangix `try` block.

## Structs and objects

A `struct` declares a named object type. Fields are declared by name and start with the value `null`. A constructor call uses the struct name with no arguments, for example `Person()`. Assign fields with dot syntax and read them with the same syntax.

Methods are declared with `fn` inside the struct body. Methods can access the current instance through `self`. Method parameters are positional and method return values use `return`.

```thangix
struct Person {
    name
    age

    fn introduce() {
        print("Hello, " + self.name)
    }

    fn birthday() {
        self.age = self.age + 1
        return self.age
    }
}

let user = Person()
user.name = "Ada"
user.age = 36
user.introduce()
print(user.birthday())
```

- Each constructor call creates an independent instance.
- Fields are initialized to `null`.
- Struct constructor arguments are not supported in this version.
- Reading or writing an undeclared field raises a runtime error.
- Calling an undeclared method or using dot access on a non-instance raises a runtime error.
- Fields and methods cannot share a name.
- Inheritance, static fields, and access modifiers are not implemented.

## Functions

```thangix
fn add(a, b) {
    return a + b
}

print(add(2, 3))
```

- Functions are declared with `fn`.
- Parameters are positional.
- The number of arguments must match the number of parameters.
- `return` exits the current function.
- A function without a return value returns `null`.
- Recursive calls are supported.
- Functions capture the lexical environment where they are declared.

## Imports and standard modules

Imports are restricted to trusted, built-in standard modules. The import statement accepts
only a bare module identifier, such as `import math`; quoted paths, relative paths,
absolute paths and URLs are rejected during parsing; unknown external module names are rejected by the runtime.

```thangix
import math
import string

print(math.sqrt(144))
print(string.upper("hello"))
```

The standard library modules currently available are `math`, `string`, `list`,
`random`, `json`, `time`, `collections`, `system`, `io`, and `file`. Their complete APIs,
argument requirements, and behavior are documented in
[`STANDARD_LIBRARY.md`](STANDARD_LIBRARY.md).

The runtime does not search the file system or network for imported modules. An unknown
module name produces a runtime error. User-defined `.thx` modules and package installation
are not supported in this version; this restriction will remain until a separately designed,
reviewed module-management feature is introduced.

## Built-in function

- `print(value, ...)`: writes values separated by spaces; accepts at most 10,000 arguments.
- `len(value)`: returns the number of elements in an array, characters in a string, or key-value pairs in a dictionary.
- `push(array, value)`: appends a value and returns the new array length.
- `pop(array)`: removes and returns the last element; empty arrays raise a runtime error.
- `range(stop)`, `range(start, stop)`, or `range(start, stop, step)`: creates an integer array. Step cannot be zero.
- String helpers: `upper`, `lower`, `trim`, `contains`, `starts_with`, `ends_with`, `replace`, `to_string`, and `to_number`.

Built-ins validate argument counts and types.

## Execution safety

The interpreter enforces a default execution-step limit of 100,000 steps per `run()` call to stop programs that run indefinitely. The counter resets at the start of each run, and execution-budget failures cannot be suppressed by `try`/`catch`. The interpreter also enforces a maximum call depth of 40 for nested function and method calls, a maximum of 100,000 items per array or dictionary, and a maximum string length of 1,000,000 characters. It also limits each validated nested value graph to 100,000 total collection items, 1,000,000 total string characters, and 100 levels of nested arrays, dictionaries, or struct instances. Shared containers are counted once, while the deepest reachable reference path is still checked; cyclic references do not cause unbounded traversal. The aggregate graph limits are checked when values are created or when collection/struct values are mutated through supported runtime operations. These limits also apply to built-in collection growth, `range()`, and standard-library string/list operations. Exceeding a limit raises a Thangix runtime error (`E2007`). Call-depth accounting is restored when calls return or fail. These are resource guards, not a total-process memory cap or a security sandbox.

## Current exclusions

Static type inference is available through `thangix check`; declared type annotations, generic syntax, user-defined modules, class inheritance, a debugger, and native compilation are not implemented. Built-in standard-module imports are supported.


## Diagnostics

The command-line interface reports structured diagnostics for lexical, syntax, and runtime errors. Each diagnostic includes a stable error code, an explanation, source file and line/column when available, a source excerpt with a caret, and a corrective hint. Runtime locations identify the statement where evaluation failed; nested function errors report the failing statement inside the function. The Python API preserves the original exception classes and message text while exposing diagnostic metadata.

## Semantic analysis

Run a static check with:

```sh
thangix check program.thx
```

A successful check prints the source path and exits with status 0. A diagnostic exits with status 1. The check command never invokes the interpreter or standard-library operations.

The `thangix check program.thx` command tokenizes and parses the source, then runs Semantic Core followed by TypeChecker. Neither pass invokes the interpreter or executes built-ins, standard-library operations, file APIs, input providers, or network providers.

Semantic Core validates visible variable and callable names, imported standard modules, function parameters, struct method context, and the placement of `return`, `break`, and `continue`. TypeChecker performs conservative value-type inference for literals, collections, operators, indexing, functions, and struct fields. It reports only incompatibilities that can be established from known types; `Any` and `Unknown` remain permissive, and uncertain mutation or alias relationships are widened or invalidated conservatively.

Static checking does not prove that a program will execute successfully. Value-dependent failures, dynamic behavior, and runtime initialization remain subject to the normal runtime checks. The normal `thangix program.thx` command retains its existing execution behavior.

Semantic diagnostics use `E5001` (undefined name), `E5002` (invalid control-flow context), `E5003` (unknown standard module), and `E5099` (unsupported Semantic Core node). Type diagnostics use `E5101`–`E5105` for known type, index, call, and member errors, `E5198` for analysis recursion exhaustion, and `E5199` for unsupported TypeChecker nodes.
