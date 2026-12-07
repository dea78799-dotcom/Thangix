# Thangix Module System Design — v0.8.0

## Status

The v0.8 local module loader, export validation, circular-import detection, cross-module static type checking, initial interpreter, isolated module environments, and opt-in CLI are implemented on the feature branch.

The CLI is available with:

```bash
python -m thangix --v08 examples/v08/main.thx
```

Without `--v08`, the existing v0.7 interpreter remains the default. The PR is still a draft and has not been merged into `main`.

## Goals

- Split programs into reusable `.thx` source files.
- Import only explicitly exported declarations.
- Resolve imported declarations and their types before execution.
- Execute each resolved module once per top-level program run.
- Keep module-level runtime environments isolated.
- Detect circular imports and report the import chain.
- Keep local module loading deterministic and dependency-free.

## Syntax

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

Named local imports are supported. Wildcard imports, aliases, package registries, and remote/network imports are out of scope.

## Language rules

1. Each source unit begins with a module identity.
2. `use` and `export` are top-level declarations.
3. Imports use a quoted relative path and an explicit name list.
4. Imported names must be unique.
5. Exported declarations must be module-level functions or records.
6. Importing a name that is not exported is a static error.
7. Private declarations are not visible to importers.
8. Imports resolve relative to the importing file, not the process working directory.
9. The `.thx` extension is required.
10. Absolute paths, URL schemes, and paths escaping the entry project root are rejected.
11. A module is cached by canonical resolved path and initialized once per run.
12. Circular imports are rejected; partially initialized module values are not exposed.
13. Imported declarations retain their static types.

## Resolution and execution

1. Parse the entry source and discover imports.
2. Resolve imports to canonical local paths under the entry project root.
3. Parse dependencies and construct the module graph.
4. Detect duplicate identities, duplicate imports/exports, missing files, and cycles.
5. Build symbol environments exposing only exported declarations.
6. Type-check the complete graph before executing the entry point.
7. Initialize dependencies before importers, once each.
8. Execute the entry function using a shared execution-step budget and output callback.

## Runtime architecture

- Each source module receives its own runtime environment.
- Imported functions execute in the environment where they were declared.
- Importing binds only the explicitly selected exported names.
- The runtime cache and environments belong to one program invocation; a new invocation starts clean.
- Module initialization currently installs function and record declarations. Top-level executable variable initializers are not supported by the grammar.
- The implementation is an initial tree-walk interpreter, not a bytecode VM or native compiler.

## Current limitations

- No wildcard imports, aliases, remote imports, package manager, or module-level variable declarations.
- AST nodes do not yet retain complete source spans, so diagnostics do not consistently include line and column.
- The v0.8 CLI is opt-in; v0.7 remains the default.
- Bytecode execution and native compilation are not implemented.
- Android packaging and runtime validation remain future work.

## Acceptance and test coverage

The automated suite covers:
- Sibling and nested relative imports.
- Cross-module function calls and static argument checking.
- Export visibility and private symbol isolation.
- Record imports and field access.
- Missing modules and exports.
- Circular imports and duplicate module identities.
- Duplicate imported names and collisions with local declarations.
- Project-root path containment and rejection of absolute/URL imports.
- Shared dependency caching in a diamond graph.
- Dependency initialization and runtime error context.
- v0.8 CLI execution and v0.7 default compatibility.

## Implementation checklist

- [x] Implement v0.8 lexer and parser syntax for modules, typed declarations, functions, imports, and exports.
- [x] Implement local module graph resolution, canonical-path caching, and cycle detection.
- [x] Implement export visibility and static type checking across module boundaries.
- [x] Implement isolated module environments, runtime exports, per-run initialization cache, and dependency-order execution.
- [x] Integrate an opt-in v0.8 CLI command without changing the v0.7 default.
- [x] Add multi-module runtime tests for imports, records, control flow, shared dependencies, and runtime diagnostics.
- [x] Update the README and v0.8 design documents to match the implemented status and limitations.

## Release policy

A successful CI run demonstrates that the checked-in tests pass on the configured Python environments. It does not establish native platform support, production readiness, or performance superiority. Keep this PR in draft until the remaining language semantics and platform validation are reviewed.
