# Immutable Package Registry v1

The registry snapshot validator adds an append-only update rule to the package integrity verifier.

## API

`validate_registry_update(previous_snapshot, proposed_snapshot)` accepts two parsed JSON-compatible objects with this shape:

```json
{
  "author/library": {
    "1.0.0": {
      "manifest": {
        "schema_version": 1,
        "name": "author/library",
        "version": "1.0.0",
        "language": "thangix",
        "entry": "src/main.thx",
        "exports": ["main"],
        "dependencies": {},
        "files": {
          "src/main.thx": "sha256:..."
        }
      },
      "manifest_sha256": "sha256:..."
    }
  }
}
```

The manifest digest is SHA-256 over canonical UTF-8 JSON: sorted keys, compact separators, and ASCII escaping. The manifest is independently validated using the package manifest v1 validator.

## Immutability rule

- New package versions may be added.
- Existing published versions must remain present.
- Existing release manifests and their digests must remain identical.
- A changed manifest under an already published version is rejected.
- A removed package or version is rejected.

The function returns a new canonical snapshot with package names and version keys sorted. It does not mutate either input.

## Limits

- 256 package names per snapshot.
- 128 versions per package.
- 4,096 total release records.
- Existing 256 KiB manifest size limit applies to each release manifest.

## Diagnostics

| Code | Meaning |
| --- | --- |
| E0560 | Invalid registry snapshot or release record |
| E0561 | Manifest digest mismatch |
| E0562 | Attempt to replace or remove an existing release |
| E0563 | Registry snapshot resource limit exceeded |

## Trust and persistence boundary

This is a pure validation function. It does not store registry state, provide database transactions, authenticate publishers, verify signatures, fetch packages, or execute package code. The registry host must persist the accepted snapshot atomically and enforce this validator on every update. Concurrent writers need compare-and-swap or transactional versioning so two updates cannot bypass the append-only rule. SHA-256 alone does not establish publisher identity or authorization.
