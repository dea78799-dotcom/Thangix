# Package Dependency Planner v1

The package dependency planner resolves dependencies declared by validated
`thangix.package.json` manifests. It is separate from the compiler's function
dependency planner and does not load, download, or execute package code.

## API

```python
from thangix.package_dependencies import resolve_dependencies, create_lockfile

plan = resolve_dependencies(root_manifest, package_index)
lockfile_text = create_lockfile(root_manifest, plan)
```

`root_manifest` is a parsed manifest object. `package_index` maps each package
name to a list of parsed candidate manifest objects for that package. Candidate
manifests are validated before planning.

The returned plan is deterministic and dependency-first. For each package it
contains the selected name and version, resolved dependency versions, and the
manifest's file digests. The lockfile is canonical JSON with stable key and
package ordering, root dependency pins, and per-file SHA-256 digests.

## Version constraints

The initial resolver supports:
- Exact versions, for example `1.2.3`.
- Caret ranges, for example `^1.2.3`.
- Tilde ranges, for example `~1.2.3`.

Caret behavior follows the zero-major compatibility rules: `^1.2.3` allows
versions below `2.0.0`, `^0.2.3` allows versions below `0.3.0`, and
`^0.0.3` allows versions below `0.0.4`. Tilde ranges allow versions below
the next minor version. Prereleases can be selected by exact version; range
constraints select stable versions only. Wildcards, comparator sets, and
disjunctions are not supported in v1.

The resolver chooses the highest compatible version, backtracks when a
candidate's transitive dependencies conflict, and rejects cycles rather than
silently producing an ambiguous graph.

## Resource bounds and diagnostics

- At most 256 package names in the supplied index.
- At most 128 candidate versions per package.
- At most 256 resolved packages.
- At most 4,096 search steps.

| Code | Meaning |
| --- | --- |
| E0540 | Required package or compatible version is unavailable |
| E0541 | Version constraints cannot be satisfied together |
| E0542 | Dependency cycle detected |
| E0543 | Invalid package index, manifest, or lockfile plan |
| E0544 | Resolution resource limit exceeded |

## Security boundary

This stage consumes manifest objects already obtained by the host. It does not
perform filesystem access, follow symlinks, download registry content, verify
file bytes against the recorded digests, authenticate publishers, or execute
package code. Those are separate resolver, integrity, trust, and sandbox gates.
