# Thangix Module System Design — v0.8.0

## Status

Approved module design aligned with the original, statically typed Thangix v0.8 core.

**Implementation status:** local module graph loading, export validation, circular-import detection, and cross-module static symbol/type checking are implemented in `thangix/v08/module_loader.py`. The initial interpreter and isolated module environments are implemented in `thangix/v08/module_runtime.py`. The runtime initializes the dependency graph in dependency order, binds explicit imports, and creates each module environment once per run. CLI integration and bytecode/native execution are not implemented yet.

The language-wide syntax and type-system decisions are recorded in `docs/LANGUAGE_DESIGN_V0.8.md`.

## Goals

- Split programs into reusable `.thx` source files.
- Import only explicitly exported declarations.
- Resolve imported declarations and their types before execution.
- Execute each resolved module once per top-level program run.
- Keep module-level variables isolated from the importing module.
- Detect circular imports and report the import chain.
- Keep local module loading deterministic and dependency-free.

## Proposed syntax

`math.thx`:

```thangix
module math;

export fn add(left: i32, right: i32) -> i32 {
    var result: i32 := left + right;
    return result;
}
```

`main.thx`:

```thangix
module app.main;

use "math.thx"::{ add };

entry fn main() -> void {
    var answer: i32 := add(10, 20);
    output(answer);
}
```

The initial implementation supports named local imports only. Wildcard imports, aliases, package registries, and remote/network imports are out of scope.

## Language rules

1. Each source unit declares its module identity with `module`.
2. `use` and `export` are top-level declarations only.
3. Imports use a quoted relative path and an explicit name list: `use "path.thx"::{ name };`.
4. Imported names must be unique within one import declaration.
5. Exported names must be declared at module scope and must be unique.
6. Importing a name that is not exported is a compile-time error.
7. A module's private declarations are not visible to its importer.
8. Imports are resolved relative to the importing file, not the process working directory.
9. The `.thx` extension is required in the initial syntax.
10. Absolute paths, URL schemes, and paths that escape the entry project directory are rejected.
11. A module is cached by its canonical resolved path and initialized once per program run.
12. A module encountered while already initializing is a circular import; the compiler reports the dependency chain and does not expose partially initialized values.
13. Imported declarations retain their declared static types. Importing does not erase or dynamically convert types.

## Resolution and type-checking phases

1. Parse the entry source and discover its imports.
2. Resolve each import to a canonical local source path under the entry project directory.
3. Parse imported modules and construct the dependency graph.
4. Detect duplicate module identities, duplicate imports/exports, missing files, and cycles.
5. Build module symbol tables and make only exported symbols visible to importers.
6. Type-check declarations and cross-module function calls before executing the entry point.
7. Execute modules in dependency order, once each, using isolated module environments.

## Runtime architecture

- The CLI supplies the entry file's resolved path to the compiler pipeline.
- A module loader owns the entry directory, dependency graph, module cache, and active import stack.
- Each module has its own symbol/type environment and runtime environment.
- Imported functions execute in the environment where they were declared, not the importer's environment.
- The output callback and execution budget are shared by the complete program run.
- The module cache is scoped to one invocation; separate runs start with a clean cache.

## Error behavior

Diagnostics should identify the source file and line/column where possible. Expected failures include missing files, invalid extensions, path traversal, duplicate module identities, parse errors in imported files, missing exports, duplicate imports/exports, incompatible imported types, and circular imports.

## Acceptance tests

- All legacy v0.7.0 regression tests remain green in the compatibility path.
- Import a typed function from a sibling module.
- Import from a nested relative directory.
- Confirm unexported declarations cannot be imported.
- Confirm missing module and missing export errors.
- Confirm cross-module argument and return types are checked before execution.
- Confirm a module's side effects occur once when it is referenced more than once.
- Confirm module-local variables do not leak into the importer.
- Confirm circular imports are rejected with a useful dependency chain.
- Confirm absolute paths, URL-like paths, and directory traversal are rejected.
- Confirm the CLI can run an entry file that imports sibling modules.

## Implementation order

- [x] Implement the v0.8 lexer and parser syntax for module declarations, typed declarations, functions, imports, and exports.
- [x] Implement local module graph resolution, canonical-path caching, and cycle detection.
- [x] Implement export visibility and static type checking across module boundaries.
- [x] Implement isolated module environments, runtime exports, per-run initialization cache, and dependency-order execution.
- [ ] Integrate an opt-in v0.8 CLI command without changing the v0.7 default.
- [x] Add multi-module runtime tests for imports, records, control flow, shared dependencies, and runtime diagnostics.
- [ ] Update the public language specification and README after runtime integration and CI validation.
