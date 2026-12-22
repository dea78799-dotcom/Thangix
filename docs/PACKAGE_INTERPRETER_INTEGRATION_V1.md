# Package Interpreter Integration v1

## Scope

The interpreter accepts an optional host-supplied `ModuleEnvironment` and supports explicit package imports:

```thx
import package "author/library" as library
print(library.exported_function())
```

The existing `import math` standard-library syntax and behavior remain unchanged.

## Host contract

The host must resolve and verify the package dependency closure, compile and evaluate package sources using a trusted execution stage, and bind exactly the manifest-declared export values with `bind_package_modules`. It then passes the resulting `ModuleEnvironment` to `Interpreter(package_modules=...)` or `run_source(..., package_modules=...)`.

Package imports only look up an exact package name in that supplied environment. They do not access the filesystem, resolve paths, contact a registry, extract archives, or load native code. Missing packages fail with E2011. A package namespace exposes only declared exports; missing exports fail with E2008. Exported Thangix functions and structs can be called or instantiated through the namespace.

## Security boundary

The interpreter does not execute package source automatically. The host is responsible for constructing export values. Only ThangixFunction and ThangixStruct exports are callable through package member-call syntax; arbitrary host callables are not invoked. A ModuleEnvironment is a capability boundary for names and values, not an OS sandbox. Do not use this in-process interpreter as isolation for mutually untrusted tenants. A future hosted package runner still needs process/container isolation and OS-enforced resource, filesystem, and network controls.

## Diagnostics

| Code | Meaning |
| --- | --- |
| E2011 | Package import unavailable because no host module environment was supplied or the exact package is absent |
| E2008 | Requested member is not a declared package export |
| E2002 | Declared package export is not callable |

## Verification

Focused tests cover explicit package import parsing, package function invocation and constant access, missing package rejection, undeclared export rejection, and unchanged standard-library imports. Full CI matrix is required before considering this stage verified.