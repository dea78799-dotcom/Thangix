# Package Multi-File Linking v1

## Import syntax

Package-internal modules use an explicit import form:

```thx
import module "src/math.thx" as math

fn run() {
    return math.add(20, 22)
}
```

This is distinct from standard-library imports (`import math`) and external package imports (`import package "author/library" as library`).

## Resolution and graph rules

- Internal imports resolve by exact, case-sensitive path against the already verified package source set.
- Targets must be valid `.thx` source paths. Absolute paths, backslashes, empty path segments, `.`, and `..` segments are rejected.
- The compiler parses all verified source files and builds an internal dependency graph.
- Modules are evaluated in deterministic dependency-first order, starting from the manifest entry. Unreachable source files are not executed.
- Missing targets, self-imports, circular imports, duplicate aliases, alias/declaration collisions, and aliases shadowing standard imports are rejected.
- Each module executes in its own interpreter environment.
- A module namespace exposes its declared top-level functions, structs, and values to importing modules. Import aliases and standard-library bindings are not re-exported.
- Only the manifest-declared exports from the entry module become visible to external package consumers.
- Functions and struct methods retain their defining module's internal import context, package dependency scope, and standard-library restrictions.
- Package-initialization step budgets are shared across all linked modules in a package; splitting initialization code across files does not multiply the budget.

## Diagnostics

| Code | Meaning |
| --- | --- |
| E0626 | Internal module path is invalid or absent from the verified source set |
| E0627 | Self-import or circular internal module dependency |
| E0628 | Duplicate module alias or alias/declaration collision |
| E2013 | Runtime internal module is unavailable in the current package context |

Existing source compilation and package execution diagnostics remain unchanged.

## Security boundary

Internal imports never read files from disk and never resolve paths against the host filesystem. The only permitted targets are source ASTs already verified in memory by the package source compiler. Unreachable source files are parsed and digest-verified but are not executed.

This feature does not provide OS-enforced CPU, memory, filesystem, or network isolation. It is not a multi-tenant sandbox.
