# Thangix Module System Design — v0.8.0

## Status

Design baseline for the v0.8.0 implementation. This document does not claim that modules are implemented.

## Goals

- Split programs into reusable `.thx` source files.
- Import only explicitly exported declarations.
- Execute each resolved module once per top-level program run.
- Keep module-level variables isolated from the importing module.
- Detect circular imports and report the import chain.
- Preserve existing v0.7.0 programs and the no-third-party-dependency policy.

## Proposed syntax

`math.thx`:

```thangix
export fn add(a, b) {
    return a + b
}

export let VERSION = "0.8"
```

`main.thx`:

```thangix
import { add, VERSION } from "./math"
print(add(10, 20))
print(VERSION)
```

The first implementation will support named imports only. Wildcard imports, aliases, package registries, and remote/network imports are out of scope.

## Language rules

1. `import` and `export` are top-level declarations only.
2. Import names must be unique within one import declaration.
3. Exported names must be declared by an exportable declaration and must be unique in a module.
4. Importing a name that is not exported is an error.
5. A module's private declarations are not visible to its importer.
6. Imports are resolved relative to the importing file, not the process working directory.
7. The extension `.thx` is added when the import path has no extension; explicit non-`.thx` extensions are rejected.
8. Absolute paths, URL schemes, and paths that escape the top-level program directory are rejected.
9. A module is cached by its canonical resolved path and initialized once per program run.
10. A module encountered while already initializing is a circular import; the runtime reports the cycle instead of exposing partially initialized values.

## Runtime architecture

- The CLI supplies the entry file's resolved path to the interpreter.
- A module loader owns the entry directory, module cache, and active import stack.
- Each module gets its own interpreter environment while sharing the top-level output callback and execution budget.
- The loader parses and executes a module once, collects its explicit exports, then provides requested names to the importer.
- The module cache is scoped to one invocation; separate program runs start with a clean cache.

## Error behavior

Errors should identify the importing file and requested module path where possible. Expected failures include missing files, invalid extensions, path traversal, parse errors in imported files, missing exports, duplicate imports/exports, and circular imports.

## Acceptance tests

- Existing v0.7.0 test suite remains green without source changes.
- Import one function and one value from a sibling module.
- Import from a nested relative directory.
- Confirm unexported declarations cannot be imported.
- Confirm missing module and missing export errors.
- Confirm a module's side effects occur once when imported more than once.
- Confirm module-local variables do not leak into the importer.
- Confirm circular imports are rejected with a useful chain.
- Confirm absolute paths, URL-like paths, and directory traversal are rejected.
- Confirm the CLI can run a main file that imports sibling modules.

## Implementation order

1. Add import/export tokens and AST/parser support.
2. Add module loader, per-module environments, exports, cache, and cycle detection.
3. Pass the entry file path from the CLI into the interpreter.
4. Add tests and runnable examples.
5. Update the language specification and README only after the implementation passes CI.
