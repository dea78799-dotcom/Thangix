import hashlib
import hmac
import json
import re

from thangix.package_manifest import ManifestValidationError, validate_manifest


MAX_PACKAGE_FILE_BYTES = 1024 * 1024
MAX_PACKAGE_PAYLOAD_BYTES = 8 * 1024 * 1024


class PackageRegistryError(ValueError):
    """A stable failure while validating host-supplied package payload bytes."""

    def __init__(self, message, *, code):
        super().__init__(message)
        self.code = code
        self.hint = "Check the package manifest and provide the exact declared file bytes."


def _fail(message, code):
    raise PackageRegistryError(message, code=code)


def _validated_manifest(manifest):
    if type(manifest) is not dict:
        _fail("Package manifest must be a parsed JSON object", "E0550")
    try:
        source = json.dumps(manifest, ensure_ascii=True, separators=(",", ":"))
        return validate_manifest(source)
    except (ManifestValidationError, TypeError, ValueError, RecursionError):
        _fail("Package manifest is invalid", "E0550")


def verify_package_files(manifest, file_contents):
    """Verify an exact mapping of declared package paths to in-memory bytes.

    This function performs no network or filesystem access. It returns a new
    dictionary containing the verified immutable byte strings.
    """
    package = _validated_manifest(manifest)
    if type(file_contents) is not dict:
        _fail("Package file contents must be a path-to-bytes object", "E0550")

    declared = package["files"]
    if set(file_contents) != set(declared):
        _fail("Package payload must contain every declared file and no extra files", "E0551")

    total_bytes = 0
    for path, content in file_contents.items():
        if type(path) is not str or type(content) is not bytes:
            _fail("Package file paths must map to byte strings", "E0550")
        size = len(content)
        if size > MAX_PACKAGE_FILE_BYTES:
            _fail("A package file exceeds the 1 MiB per-file limit", "E0552")
        total_bytes += size
        if total_bytes > MAX_PACKAGE_PAYLOAD_BYTES:
            _fail("Package payload exceeds the 8 MiB total size limit", "E0552")

    verified = {}
    for path in sorted(declared):
        expected = declared[path][len("sha256:"):]
        actual = hashlib.sha256(file_contents[path]).hexdigest()
        if actual != expected:
            _fail("Package file content does not match its declared SHA-256 digest", "E0553")
        verified[path] = file_contents[path]
    return verified


MAX_REGISTRY_PACKAGES = 256
MAX_REGISTRY_VERSIONS_PER_PACKAGE = 128
MAX_REGISTRY_RELEASES = 4096
_MANIFEST_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_PACKAGE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}/[a-z0-9][a-z0-9._-]{0,63}$")


def _canonical_manifest_bytes(manifest):
    return json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def _validated_registry_snapshot(snapshot):
    if type(snapshot) is not dict or len(snapshot) > MAX_REGISTRY_PACKAGES:
        _fail("Registry snapshot must be an object with at most 256 packages", "E0560")

    normalized = {}
    release_count = 0
    for package_name, versions in snapshot.items():
        if (
            type(package_name) is not str
            or not _PACKAGE_NAME.fullmatch(package_name)
            or type(versions) is not dict
            or not versions
        ):
            _fail("Registry package entries must use valid names and contain release versions", "E0560")
        if len(versions) > MAX_REGISTRY_VERSIONS_PER_PACKAGE:
            _fail("Registry package exceeds the 128-version limit", "E0563")

        normalized_versions = {}
        for version, record in versions.items():
            release_count += 1
            if release_count > MAX_REGISTRY_RELEASES:
                _fail("Registry snapshot exceeds the 4096-release limit", "E0563")
            if (
                type(version) is not str
                or type(record) is not dict
                or set(record) != {"manifest", "manifest_sha256"}
                or type(record["manifest_sha256"]) is not str
                or not _MANIFEST_DIGEST.fullmatch(record["manifest_sha256"])
            ):
                _fail("Registry release record has an invalid shape", "E0560")

            manifest = _validated_manifest(record["manifest"])
            if manifest["name"] != package_name or manifest["version"] != version:
                _fail("Registry release identity does not match its index key", "E0560")

            actual_digest = "sha256:" + hashlib.sha256(
                _canonical_manifest_bytes(manifest)
            ).hexdigest()
            if not hmac.compare_digest(actual_digest, record["manifest_sha256"]):
                _fail("Registry release manifest digest does not match its content", "E0561")

            normalized_versions[version] = {
                "manifest": manifest,
                "manifest_sha256": actual_digest,
            }
        normalized[package_name] = dict(sorted(normalized_versions.items()))

    return dict(sorted(normalized.items()))


def validate_registry_update(previous_snapshot, proposed_snapshot):
    """Validate an append-only registry snapshot update.

    Existing package versions are immutable: a proposed snapshot must preserve
    each previous release record exactly. New versions may be added. This pure
    function does not persist state or perform network/filesystem operations.
    """
    previous = _validated_registry_snapshot(previous_snapshot)
    proposed = _validated_registry_snapshot(proposed_snapshot)

    for package_name, versions in previous.items():
        proposed_versions = proposed.get(package_name)
        if proposed_versions is None:
            _fail("Registry update cannot remove a published package", "E0562")
        for version, record in versions.items():
            if proposed_versions.get(version) != record:
                _fail("Registry update cannot replace or remove a published version", "E0562")

    return proposed


class PackageAcquisitionError(PackageRegistryError):
    """A stable failure while acquiring a registry-pinned package release."""


def acquire_package(registry_snapshot, lockfile, package_name, file_contents):
    """Return verified in-memory package bytes for one exact lockfile-pinned release.

    The registry snapshot is validated before use. The lockfile must select exactly
    one matching name/version and carry the same declared file digests as the
    registry manifest. No network, filesystem, extraction, persistence, or code
    execution is performed.
    """
    try:
        snapshot = _validated_registry_snapshot(registry_snapshot)
    except PackageRegistryError as exc:
        raise PackageAcquisitionError(str(exc), code=exc.code) from exc

    if type(package_name) is not str or not _PACKAGE_NAME.fullmatch(package_name):
        _fail_acquisition("Requested package name is invalid", "E0570")

    versions = snapshot.get(package_name)
    if not versions:
        _fail_acquisition("Requested package is not present in the registry snapshot", "E0570")

    if (
        type(lockfile) is not dict
        or set(lockfile) != {"schema_version", "root", "packages"}
        or type(lockfile["schema_version"]) is not int
        or lockfile["schema_version"] != 1
        or type(lockfile["root"]) is not dict
        or set(lockfile["root"]) != {"name", "version", "dependencies"}
        or type(lockfile["root"]["name"]) is not str
        or type(lockfile["root"]["version"]) is not str
        or type(lockfile["root"]["dependencies"]) is not dict
        or type(lockfile["packages"]) is not list
        or len(lockfile["packages"]) > 256
    ):
        _fail_acquisition("Lockfile has an invalid v1 structure", "E0571")

    selected = None
    seen_names = set()
    for item in lockfile["packages"]:
        if (
            type(item) is not dict
            or set(item) != {"name", "version", "dependencies", "files"}
            or type(item["name"]) is not str
            or type(item["version"]) is not str
            or type(item["dependencies"]) is not dict
            or type(item["files"]) is not dict
        ):
            _fail_acquisition("Lockfile contains an invalid package record", "E0571")
        if item["name"] in seen_names:
            _fail_acquisition("Lockfile contains duplicate package names", "E0571")
        seen_names.add(item["name"])
        if item["name"] == package_name:
            selected = item

    if selected is None or selected["version"] not in versions:
        _fail_acquisition("Requested package release is not pinned by the lockfile", "E0571")

    manifest = versions[selected["version"]]["manifest"]
    if selected["files"] != manifest["files"]:
        _fail_acquisition("Lockfile file digests do not match the registry release", "E0571")

    try:
        verified_files = verify_package_files(manifest, file_contents)
    except PackageRegistryError as exc:
        raise PackageAcquisitionError(str(exc), code=exc.code) from exc

    return {
        "name": package_name,
        "version": selected["version"],
        "manifest": manifest,
        "files": verified_files,
    }


def _fail_acquisition(message, code):
    raise PackageAcquisitionError(message, code=code)


class PackageInstallationError(PackageRegistryError):
    """A stable failure while preparing an atomic installed-package store."""


def install_acquired_packages(installed_store, acquired_packages):
    """Return a new immutable-version package store after validating a batch.

    This is a pure in-memory state transition. It does not write to disk, execute
    package code, or mutate either input. Reinstalling identical releases is
    idempotent; replacing an installed package name is rejected.
    """
    if type(installed_store) is not dict or len(installed_store) > 256:
        _fail_install("Installed package store must contain at most 256 packages", "E0580")
    if type(acquired_packages) not in (list, tuple) or len(acquired_packages) > 256:
        _fail_install("Acquisition batch must contain at most 256 packages", "E0582")

    next_store = {}
    for name, record in installed_store.items():
        if (
            type(name) is not str
            or not _PACKAGE_NAME.fullmatch(name)
            or type(record) is not dict
            or set(record) != {"version", "manifest", "files"}
            or type(record["version"]) is not str
        ):
            _fail_install("Installed package store contains an invalid record", "E0580")
        try:
            manifest = _validated_manifest(record["manifest"])
            files = verify_package_files(manifest, record["files"])
        except PackageRegistryError as exc:
            raise PackageInstallationError(str(exc), code="E0580") from exc
        if manifest["name"] != name or manifest["version"] != record["version"]:
            _fail_install("Installed package identity does not match its record", "E0580")
        next_store[name] = {
            "version": record["version"],
            "manifest": manifest,
            "files": files,
        }

    seen = set()
    pending = []
    for package in acquired_packages:
        if (
            type(package) is not dict
            or set(package) != {"name", "version", "manifest", "files"}
            or type(package["name"]) is not str
            or not _PACKAGE_NAME.fullmatch(package["name"])
            or type(package["version"]) is not str
        ):
            _fail_install("Acquired package has an invalid record shape", "E0580")
        name = package["name"]
        if name in seen:
            _fail_install("Acquisition batch contains duplicate package names", "E0582")
        seen.add(name)

        try:
            manifest = _validated_manifest(package["manifest"])
            files = verify_package_files(manifest, package["files"])
        except PackageRegistryError as exc:
            raise PackageInstallationError(str(exc), code=exc.code) from exc
        if manifest["name"] != name or manifest["version"] != package["version"]:
            _fail_install("Acquired package identity does not match its manifest", "E0580")

        candidate = {
            "version": package["version"],
            "manifest": manifest,
            "files": files,
        }
        existing = next_store.get(name)
        if existing is not None:
            if existing != candidate:
                _fail_install("Installed package releases are immutable and cannot be replaced", "E0581")
            continue
        pending.append((name, candidate))

    if len(next_store) + len(pending) > 256:
        _fail_install("Installed package store exceeds the 256-package limit", "E0582")

    for name, candidate in pending:
        next_store[name] = candidate
    return {name: next_store[name] for name in sorted(next_store)}


def _fail_install(message, code):
    raise PackageInstallationError(message, code=code)
