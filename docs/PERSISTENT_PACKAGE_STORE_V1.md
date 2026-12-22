# Persistent Package Store v1

The persistent package store serializes the validated in-memory package store to one local JSON file.

## API

- `save_package_store(path, installed_store)` validates the complete store and writes it atomically.
- `load_package_store(path)` reads the file, decodes package bytes, and revalidates manifests, identities, exact file sets, size bounds, and SHA-256 digests.
- `PackageStoreError` exposes a stable diagnostic `.code`.

## Format and limits

Schema version 1 stores a deterministic package list. Each package contains its name, version, manifest, and a path-to-base64 mapping for file bytes. JSON uses sorted keys, compact separators, and ASCII escaping.

- Maximum serialized store size: 64 MiB.
- Maximum packages: 256 (inherited from the installation state engine).
- Per-file and aggregate package payload limits remain 1 MiB and 8 MiB.
- Unsupported schema versions, duplicate package names, invalid base64, malformed records, and digest mismatches are rejected.

## Write behavior

The target's parent directory must already exist and be a trusted directory. The writer creates a temporary file in that same directory, writes and fsyncs it, then uses `os.replace` for atomic replacement. On POSIX it also fsyncs the parent directory. Temporary files are cleaned up after failures.

The target must be a regular file or absent; symlink and non-regular targets are rejected. The loader uses `O_NOFOLLOW` where the platform provides it.

## Security and concurrency boundaries

This module does not fetch packages, extract archives, execute package code, or create parent directories. SHA-256 verifies package bytes against the manifest; it does not authenticate publishers.

The caller must protect the parent directory and coordinate concurrent writers. The implementation does not provide a cross-process lock or compare-and-swap protocol, and path checks cannot eliminate every filesystem race if an attacker can modify the trusted parent directory concurrently. It is therefore intended for a host-controlled local store, not an attacker-writable directory.
