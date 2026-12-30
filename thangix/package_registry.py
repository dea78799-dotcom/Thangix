import hashlib
import json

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
