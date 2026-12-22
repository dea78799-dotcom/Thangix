# Package Installation State Engine v1

`install_acquired_packages(installed_store, acquired_packages)` prepares an atomic, immutable-version update to an in-memory installed-package store.

## Contract

- Accepts an existing store and a batch of acquisition results produced by the package acquisition API.
- Revalidates each package manifest, identity, exact file set, size bounds, and SHA-256 file digests before adding it.
- Rejects duplicate package names in one batch.
- Rejects replacement of an installed package name, including attempts to change its version or contents.
- Treats reinstalling an identical release as idempotent.
- Returns a new store in deterministic package-name order.
- Does not mutate either input. If any record fails validation, no updated store is returned.

## Store format

```python
{
    "author/library": {
        "version": "1.0.0",
        "manifest": validated_manifest,
        "files": {"src/main.thx": b"..."},
    }
}
```

## Limits and diagnostics

The store and each installation batch are limited to 256 packages.

| Code | Meaning |
| --- | --- |
| E0580 | Invalid installed-store or acquisition record / identity |
| E0581 | Attempt to replace an immutable installed release |
| E0582 | Duplicate package in batch or package-count limit exceeded |
| E0550–E0553 | Existing manifest and payload validation failures |

## Security and persistence boundary

This version is deliberately an in-memory state transition, not a disk installer. It does not create directories, write files, extract archives, resolve symlinks, run package code, or persist state. A future filesystem installer must add a separately reviewed path policy, symlink-safe staging, atomic commit/rollback, and platform-specific durability tests before it can claim persistent installation.
