# Thangix Language Design — Core v0.8

## Decision record

- Language identity: **Thangix**, an original general-purpose language.
- Syntax direction: **distinctive and independently designed**. It may use familiar programming concepts, but it must not imitate C or C++ grammar wholesale.
- Type system: **static typing**.
- Platforms: Windows and Android, with a portable interpreter as the first execution target.
- Compatibility: v0.7.0 remains the documented legacy syntax during the transition. The new core is introduced as a versioned language design, not silently substituted into the old interpreter.
- Status: approved design direction; not yet implemented.

## Design principles

1. Explicit structure without copying another language's surface syntax.
2. Types are checked before program execution.
3. Declarations, functions, modules, and data structures have clear boundaries.
4. Readability and predictable semantics take priority over minimizing character count.
5. The language should scale from small scripts to multi-file applications.
6. The first implementation remains dependency-free and portable.

## Core syntax proposal

The following examples define the intended v0.8 syntax. They are design examples until the parser, type checker, and runtime implement them.

### Program and module

```thangix
module app.main;

use "math.thx"::{ add, clamp };

entry fn main() -> void {
    var first: i32 := 12;
    var second: i32 := 8;
    var result: i32 := add(first, second);

    output(result);
}
```

- Every source unit declares its module identity.
- `use "path"::{ name }` imports selected public declarations.
- `entry` marks the program entry function.
- Statements end with semicolons; blocks use braces.
- Imports are resolved relative to the importing source file.

### Typed declarations

```thangix
var score: i32 := 100;
const title: text := "Thangix";
var ratio: f64 := 3.5;
var active: bool := true;
```

Initial primitive types:

| Type | Meaning |
|---|---|
| `i32` | Signed 32-bit integer |
| `i64` | Signed 64-bit integer |
| `f32` | 32-bit floating-point number |
| `f64` | 64-bit floating-point number |
| `bool` | Boolean |
| `text` | UTF-8 text value |
| `void` | No return value |

The initial type system is explicit: each variable and function parameter must declare a type. Type inference is deferred until a later design review. Implicit narrowing and implicit conversion between unrelated types are forbidden.

### Functions

```thangix
export fn add(left: i32, right: i32) -> i32 {
    var total: i32 := left + right;
    return total;
}
```

- Function parameters always declare types.
- Every function declares a return type.
- A `void` function cannot return a value.
- A non-`void` function must return a value on every valid control-flow path.
- Recursion is supported after static name and type resolution.

### Conditions and iteration

```thangix
if score >= 60 {
    output("passed");
} else {
    output("try again");
}

for index: i32 in range(0, 5) {
    output(index);
}

while active {
    active := false;
}
```

Conditions must have type `bool`. Loop variables have an explicit type. The assignment operator is `:=`; declaration initialization uses the same operator after the declared type.

### Records

```thangix
record Person {
    name: text;
    age: i32;
}

fn describe(person: Person) -> text {
    return person.name;
}
```

Records define statically known fields. Field access is checked before execution. Methods, constructors, interfaces, inheritance, and generics require separate design decisions and are not implicitly promised by this proposal.

## Grammar conventions

The grammar will be specified formally in a later implementation milestone. The following conventions are fixed for the first core:

- Identifiers are case-sensitive.
- Keywords are reserved.
- A semicolon terminates a simple statement.
- Braces delimit blocks and record bodies.
- `:` introduces a declared type.
- `:=` initializes or assigns a variable.
- `->` introduces a function return type.
- `::{...}` selects imported names.
- `export` makes a top-level declaration available to other modules.
- `entry` identifies the executable entry function.

## Static type checking

The implementation must introduce a type-checking phase between parsing and execution:

1. Lex source text into tokens.
2. Parse tokens into an abstract syntax tree.
3. Resolve module names and declarations.
4. Build symbol/type environments.
5. Validate expressions, assignments, calls, returns, conditions, and record fields.
6. Execute only when all compile-time checks succeed.

The initial checker must reject at least:

- Assigning a value of an incompatible type.
- Passing an argument with the wrong type.
- Calling an unknown function or using an unknown name.
- Returning a value inconsistent with the declared return type.
- Returning no value from a non-`void` function on a reachable path.
- Using a non-`bool` condition.
- Reading or writing an unknown record field.
- Importing a private or nonexistent declaration.

Runtime checks remain necessary for bounds, division by zero, resource limits, and other dynamic failures.

## Module system alignment

The module system must use the v0.8 syntax:

`use "math.thx"::{ add, clamp };`

Exported declarations use `export`. Module-local declarations remain private. Modules execute once per program run and are cached by canonical resolved path. Circular imports are rejected with an informative dependency chain.

Only relative local `.thx` paths are supported initially. Absolute paths, URL schemes, and paths escaping the entry project root are rejected. Remote imports and package registries are out of scope.

## Implementation roadmap

1. **Language foundation:** token and grammar redesign, typed AST, semicolon handling, module declaration.
2. **Static semantics:** symbol table, type representation, name resolution, type checker, useful diagnostics.
3. **Execution:** typed runtime integration while preserving the v0.7 interpreter as a compatibility path during migration.
4. **Modules:** `use`, `export`, module loader, isolated module scopes, cache, cycle detection.
5. **Data model:** records and statically checked field access.
6. **Validation:** tests for positive and negative typing cases, regression tests, Windows/Linux CI, and Android execution checks.

## Non-goals for the first v0.8 core

- Copying C/C++ syntax or memory model.
- Raw pointers and manual memory management.
- Native machine-code compilation.
- Operator overloading.
- Generics and inheritance.
- Remote code imports.
- Unchecked implicit type conversions.

These features may be evaluated later, independently, with explicit safety and compatibility requirements.

## Compatibility and release policy

- Do not rewrite or break v0.7.0 examples as part of a documentation-only design change.
- Do not label the new syntax as implemented until lexer, parser, type checker, runtime, and tests support it.
- Prefer a staged migration or a clearly versioned compiler mode over silently changing the meaning of existing programs.
- Update the public language specification only when implementation behavior is verified by tests.
