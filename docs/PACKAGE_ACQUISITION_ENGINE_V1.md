# Package Acquisition Engine v1

`acquire_package(registry_snapshot, lockfile, package_name, file_contents)` validates and returns one package release selected by a Thangix v1 lockfile.

## Validation sequence

1. Validate and canonicalize the supplied immutable registry snapshot, including each release manifest and its canonical SHA-256 digest.
2. Validate the lockfile v1 structure and reject duplicate package names.
3. Require the requested package and exact version to be present in both the registry snapshot and lockfile.
4. Require the lockfile's file-digest map to exactly match the selected registry manifest.
5. Verify that the supplied in-memory payload contains exactly the declared files, respects the existing 1 MiB per-file and 8 MiB total limits, and matches every SHA-256 digest.
6. Return a new result object containing the selected name, version, validated manifest, and verified byte strings.

The function does not mutate its inputs.

## API result

The result has this shape:

```python
{
    "name": "author/library",
    "version": "1.0.0",
    "manifest": validated_manifest,
    "files": {"src/main.thx": b"..."},
}
```

## Diagnostics

| Code | Meaning |
| --- | --- |
| E0570 | Invalid package name or release absent from registry snapshot |
| E0571 | Invalid lockfile, missing lockfile pin, duplicate package, or digest-map mismatch |
| E0550–E0553 | Existing package payload validation failures |
| E0560–E0563 | Existing registry snapshot validation failures |

## Security boundary

- All inputs are already available in memory; there is no network or filesystem access.
- No archive parsing or extraction is performed.
- No package code is loaded or executed.
- SHA-256 checks content consistency, not publisher identity or authorization.
- This API verifies one package payload; it does not install packages or persist an acquisition cache.
- A caller must obtain the registry snapshot and lockfile from trusted, authenticated sources before acquisition.
