# Package Registry Integrity v1

`verify_package_files(manifest, file_contents)` verifies a host-supplied package payload against the SHA-256 digests declared by a validated package manifest.

## Contract

- `manifest` is a parsed package-manifest JSON object and is validated again at this boundary.
- `file_contents` must be a dictionary mapping each declared relative POSIX path to an exact `bytes` value.
- The payload must contain every declared file and no undeclared file.
- Every file digest is checked with SHA-256 before a new path-to-bytes dictionary is returned.
- The caller's manifest and payload mapping are not modified.

## Resource limits

- 1 MiB maximum per file.
- 8 MiB maximum across the complete package payload.
- The manifest's existing limit of 1,024 declared files also applies.

## Diagnostics

| Code | Meaning |
| --- | --- |
| E0550 | Invalid manifest or payload shape |
| E0551 | Missing or undeclared payload file |
| E0552 | Per-file or total payload size limit exceeded |
| E0553 | File bytes do not match the declared SHA-256 digest |

## Security boundary

The verifier operates only on bytes already supplied by the host. It does not fetch URLs, access the filesystem, inspect symlinks, extract archives, authenticate publishers, or execute package code. A matching digest proves consistency with the supplied manifest; it does not prove who created or authorized that manifest. Registry transport, publisher signatures, archive extraction policy, and sandboxed execution remain separate gates.
