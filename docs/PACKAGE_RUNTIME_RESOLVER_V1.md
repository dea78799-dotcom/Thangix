# Package Runtime Resolver v1

`resolve_installed_package(installed_store, package_name, version=None)` validates an installed package store and produces a deterministic runtime load plan.

## Result

The result contains:

- `root`: the requested package module record.
- `modules`: all transitive dependencies in dependency-first order, followed by the root package.

Each module record contains its package name and version, declared entry path, explicit exports, resolved dependency version pins, and verified file bytes.

## Resolution rules

- Revalidates every installed package manifest, identity, exact file set, size bound, and SHA-256 digest before resolution.
- Resolves only packages present in the supplied installed store.
- Enforces each dependency's exact, caret, or tilde semantic-version constraint using the existing deterministic dependency planner.
- Rejects missing dependencies, incompatible versions, cycles, invalid store records, and a mismatched requested root version.
- Returns fresh module/file mappings and does not mutate the supplied store.
- Produces stable dependency-first ordering.

## Diagnostics

| Code | Meaning |
| --- | --- |
| E0600 | Invalid package name or root package not installed |
| E0601 | Required dependency is not installed |
| E0602 | Installed dependency version does not satisfy its constraint |
| E0603 | Dependency cycle |
| E0604 | Requested root version mismatch |
| E0605 | Corrupt installed store or integrity/resolution failure |

## Runtime and security boundary

This API is a host-side resolver only. It does not parse or execute package source, load native code, modify the interpreter import syntax, fetch packages, or grant filesystem/network access. A future runtime integration must separately define module environments, export binding, execution budgets, and isolation for untrusted code.
