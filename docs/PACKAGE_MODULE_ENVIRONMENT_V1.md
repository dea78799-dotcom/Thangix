# Package Module Environment v1

## Status

Draft implementation. This stage defines host-side export binding only. It does not execute package source and does not change the language import syntax.

## API

`bind_package_modules(runtime_plan, module_values) -> ModuleEnvironment`

The runtime plan is the dependency-first result returned by `resolve_installed_package`. Each module record must contain the exact fields `name`, `version`, `entry`, `exports`, `dependencies`, and `files`.

The host supplies one pre-evaluated symbol dictionary for each package. The key set must exactly match the manifest's declared exports. Missing exports, undeclared symbols, extra package namespaces, malformed records, duplicate packages, dependency order violations, and dependency version mismatches are rejected.

The resulting `ModuleEnvironment` provides deterministic package lookup. Each `PackageModule` exposes:
- `name` and `version`;
- `exports`, `export_names`, `get(name)`, item lookup, and attribute lookup for declared exports only;
- `dependencies`, containing only the package's direct resolved dependencies.

The module and environment mappings are read-only. Export values themselves are references supplied by the host and are not deep-frozen.

## Diagnostics

| Code | Meaning |
| --- | --- |
| E0610 | Invalid runtime plan, module record, duplicate package, or package-set mismatch |
| E0611 | Export namespace does not exactly match declared exports |
| E0612 | Dependency is missing, ordered incorrectly, or pinned to another version |

## Security boundary

This API is a binding layer, not a sandbox. It does not parse or execute package source, load native code, access the filesystem or network, or authenticate publishers. The caller must only provide values created by a separately trusted and resource-limited execution stage. Python objects passed as export values can retain their own mutability and capabilities; hosts must not expose privileged objects to untrusted package code.

The dependency-first plan is revalidated for package uniqueness, direct dependency presence, and exact dependency versions before binding. A package receives references to its direct dependencies only; transitive dependencies are not injected implicitly.

## Verification

Focused tests cover declared-export binding, missing and undeclared exports, unknown package namespaces, duplicate packages, dependency ordering and version pins, root ordering, read-only mappings, and unknown export lookup.

The full repository CI matrix remains the authoritative execution evidence. This stage is not considered verified until all configured CI jobs pass.
