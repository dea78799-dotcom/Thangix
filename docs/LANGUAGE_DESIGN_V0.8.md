# Thangix Language Design — Core v0.8

## Decision record

- Language identity: **Thangix**, an original general-purpose language.
- Syntax direction: distinctive and independently designed, using familiar programming concepts without copying another language's grammar wholesale.
- Type system: static typing checked before execution.
- Platforms: Windows and Android are targets; the current implementation is a Python-hosted interpreter and has not yet been packaged or validated as a native Windows/Android runtime.
- Compatibility: v0.7.0 remains the legacy default. v0.8 is selected explicitly with `--v08`.
- Status: the v0.8 lexer, parser, typed AST, static checker, local module loader, initial interpreter, opt-in CLI, Typed IR, CFG v0.1, TAC v0.1, register bytecode v0.1, verifier, and Python-hosted bytecode VM are implemented on the feature branch. This is experimental, not a stable language release.

## Design principles

1. Explicit structure and predictable semantics.
2. Static type checking before execution.
3. Clear boundaries between declarations, functions, modules, and records.
4. Readability over minimizing character count.
5. A module system suitable for multi-file programs.
6. A dependency-free reference implementation.

## Core syntax

The following examples are supported by the current v0.8 parser/runtime unless a limitation is stated below.

### Program and module

```thangix
module app.main;

use "math.thx"::{ add };

entry fn main() -> void {
    var first: i32 := 12;
    var second: i32 := 8;
    var result: i32 := add(first, second);
    output(result);
}
```

- Every source unit begins with a module identity.
- `use "path.thx"::{ name }` imports explicitly selected declarations.
- `entry` marks the executable entry function.
- Simple statements end with semicolons; blocks use braces.
- Imports resolve relative to the importing file and are restricted to the entry project's local directory tree.

### Types and declarations

Supported type names in the checker are `i32`, `i64`, `f32`, `f64`, `bool`, `text`, and `void`.

Current inference rules:
- Integer literals infer as `i32` and must fit the signed 32-bit range.
- Floating-point literals infer as `f64`.
- Boolean literals infer as `bool`.
- String literals infer as `text`.
- Explicit numeric conversion calls are supported: `i32(value)`, `i64(value)`, `f32(value)`, and `f64(value)`. Conversions require one numeric argument. Integer conversions truncate no fractional values: a floating input must be finite and mathematically whole, and the result must fit the target range. Floating conversions reject non-finite/out-of-range values; `f32` rounds to IEEE-754 binary32 precision.
- Variables and constants are currently declared inside function blocks. Top-level variable declarations are not part of the implemented grammar.

Example:

```thangix
entry fn main() -> void {
    var score: i32 := 100;
    const title: text := "Thangix";
    var ratio: f64 := 3.5;
    var active: bool := true;
}
```

### Functions

```thangix
export fn add(left: i32, right: i32) -> i32 {
    var total: i32 := left + right;
    return total;
}
```

- Parameters and return types are explicit.
- `void` functions cannot return a value.
- Non-`void` functions must return a compatible value on every path according to the current conservative checker.
- Recursion is supported by name resolution and runtime function calls.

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

Conditions must be `bool`. Loop variables declare their type. `break` and `continue` are valid only inside loops.

### Records

```thangix
export record Person {
    name: text;
    age: i32;
}

fn read_age(person: Person) -> i32 {
    return person.age;
}
```

Records have statically checked fields. Runtime construction currently uses a zero-argument constructor and initializes fields to `none`/null-like values. Field assignment and reading are supported. Methods, constructors with parameters, interfaces, inheritance, and generics are not implemented.

## Implemented language pipeline

1. Lexer with source line/column tokens and string escapes.
2. Parser producing a typed AST.
3. Local module graph resolution, export checks, canonical-path caching, and cycle detection.
4. Cross-module static type checking.
5. Initial tree-walk interpreter with isolated module environments and dependency-order initialization.
6. Typed IR v0.1: immutable, typed IR nodes for expressions, statements, functions, records, imports, and complete module projects.
7. CFG v0.1: typed functions lowered into validated basic blocks with explicit branch, loop, jump, return, and unreachable terminators.
8. TAC v0.1: CFG expressions lowered into typed temporary values and three-address operations, including arithmetic, calls, casts, record fields, indexing, stores, and iterator control.
9. Register bytecode v0.1: TAC is lowered into integer register slots, immutable bytecode blocks, and typed terminators; a structural verifier checks register bounds, opcodes, block edges, and return shapes.
10. Bytecode VM v0.1: a Python-hosted register VM executes arithmetic, casts, calls, built-ins, records, arrays, iterators, branches, loops, and returns. It is exposed through the Python API, not the CLI.
11. Opt-in CLI: `python -m thangix --v08 path/to/main.thx`.

The legacy command without `--v08` continues to use v0.7.

## Current limitations

- Typed IR v0.1 is a typed tree; CFG v0.1 is a basic-block graph; TAC v0.1 materializes expressions into three-address operations. Bytecode v0.1 is a register-based in-memory instruction format with a structural verifier and Python-hosted VM. It has no stable serialized binary encoding, native compiler, package manager, debugger, or language-level exception system.
- Bytecode v0.1 currently evaluates logical `and` / `or` eagerly, unlike the tree-walk interpreter's short-circuit behavior. This semantic mismatch must be fixed before bytecode is considered conformant.
- TAC currently uses source variable names as local storage identities, so nested shadowed variables with the same name are not yet represented as distinct registers.
- No top-level variable declarations.
- No function values, lambdas, method syntax, generic types, or user-defined operator overloads.
- Arrays require at least one element in a literal because explicit empty-array type syntax is not implemented.
- Type diagnostics do not yet consistently attach source spans from AST nodes.
- The interpreter is Python-hosted; Windows CI passing does not mean a standalone native Windows binary exists. Android packaging/runtime validation remains outstanding.
- Runtime numeric values are tagged with their Thangix type. `i32` and `i64` arithmetic checks signed-width overflow; integer division truncates toward zero and remainder follows that quotient rule. `f32` rounds after conversion and each arithmetic operation; `f64` uses Python's IEEE-754 binary64 representation. Division and remainder by zero are runtime errors.

## Module system

Only relative local `.thx` imports are supported. Absolute paths, URL-like paths, invalid extensions, paths escaping the entry root, missing exports, duplicate identities, and circular imports are rejected. Each module has its own runtime environment; only explicitly imported exports are bound into the importer. A module graph is initialized once per interpreter run in dependency order.

## Validation and release policy

- Keep v0.7 behavior as the default compatibility path.
- Do not claim native compilation or platform-native runtime support until implemented and tested.
- Keep implementation status and limitations synchronized across README and design documents.
- A green CI run validates the tested Python environments and test suite; it does not establish production readiness or performance superiority.
- Treat v0.8 as experimental until semantics, diagnostics, platform packaging, and a broader conformance suite are complete.
