# Thangix Language Specification — v0.2.0

This document describes the implemented language surface in Thangix v0.2.0.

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

## Execution safety

The interpreter enforces an execution-step limit to stop programs that run indefinitely. This is a resource guard, not a security sandbox.

## Current exclusions

Arrays, dictionaries, imports/modules, classes, static types, exceptions in the language, a debugger, and native compilation are not implemented in v0.2.0.
