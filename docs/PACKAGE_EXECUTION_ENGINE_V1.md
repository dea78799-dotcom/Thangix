# Package Execution Engine v1

## API

`execute_package_plan(runtime_plan, compilations, ...)` executes a dependency-first runtime plan and returns a `ModuleEnvironment` containing the package namespaces.

Each compilation must be created with `compile_package_sources(manifest, file_contents)`. The engine compares the compilation's SHA-256 file digest map with the exact byte payload in the runtime plan before executing any package.

## Execution model

- Packages execute in the runtime plan's dependency-first order.
- Only each package's manifest entry AST is executed; additional `.thx` source files are syntax-checked by the source compiler but are not linked or executed in v1.
- Every package gets a fresh Thangix `Interpreter` environment.
- Only manifest-declared direct dependencies are visible through `import package "author/library" as alias`.
- Only manifest-declared exports are added to the resulting read-only `PackageModule`.
- Package functions and structs retain their defining package environment through their interpreter closures.
- The default per-package instruction budget is 100,000 steps; the default aggregate initialization budget is 1,000,000 steps. Both are bounded and configurable within hard limits.

## Standard-library profile

The default package profile permits only `math`, `string`, `list`, `random`, `json`, and `collections`. It blocks `file`, `io`, `language`, `system`, and `time` unless a host deliberately supplies a broader profile. The regular Interpreter default remains unchanged for non-package programs.

## Diagnostics

| Code | Meaning |
| --- | --- |
| E0630 | Package imports a standard module blocked by its execution profile |
| E0631 | Package instruction or nesting budget exceeded |
| E0632 | Invalid runtime plan, compilation set, dependency import, or export initialization |
| E0633 | Compiled source digests do not match the runtime package payload |
| E0634 | Package source failed during bounded interpreter execution |

## Security boundary

The engine does not access the network, read package files from disk, extract archives, load native code, or execute arbitrary host callables. It executes parsed Thangix ASTs in-process and limits interpreter steps and call depth. These controls do not provide OS-enforced memory, CPU, filesystem, or network isolation. This engine is not a multi-tenant sandbox and must not be used to run mutually untrusted users' code in one host process.

## Verification

Focused tests cover dependency-first linking, direct-dependency isolation, blocked filesystem imports, exact source-payload matching, export visibility, and execution budgets. GitHub Actions is the authoritative full-suite verification.