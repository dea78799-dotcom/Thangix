# Thangix Language Specification — v0.4.0

This document describes the implemented language surface in Thangix v0.4.0.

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

## Built-in function

- `print(value, ...)`: writes values separated by spaces.
- `len(value)`: returns the number of elements in an array or characters in a string.
- `push(array, value)`: appends a value and returns the new array length.
- `pop(array)`: removes and returns the last element; empty arrays raise a runtime error.

Built-ins validate argument counts and types.

## Execution safety

The interpreter enforces an execution-step limit to stop programs that run indefinitely. This is a resource guard, not a security sandbox.

## Current exclusions

Dictionaries, imports/modules, classes, static types, exceptions in the language, a debugger, and native compilation are not implemented in v0.4.0.
