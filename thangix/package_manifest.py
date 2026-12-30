import json
import re
from pathlib import PurePosixPath, PureWindowsPath


MAX_MANIFEST_BYTES = 256 * 1024
MAX_EXPORTS = 256
MAX_DEPENDENCIES = 128
MAX_FILES = 1024

_TOP_LEVEL_KEYS = {
    "schema_version",
    "name",
    "version",
    "language",
    "entry",
    "exports",
    "dependencies",
    "files",
}
_PACKAGE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}/[a-z0-9][a-z0-9._-]{0,63}$")
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SEMVER = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")


class ManifestValidationError(ValueError):
    """A stable, user-facing package manifest validation failure."""

    def __init__(self, message, *, code="E0501"):
        super().__init__(message)
        self.code = code
        self.hint = "Review thangix.package.json against the package manifest v1 schema."


def _fail(message, code):
    raise ManifestValidationError(message, code=code)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _fail("Manifest contains a duplicate JSON key", "E0501")
        result[key] = value
    return result


def _valid_package_name(value):
    if type(value) is not str or not _PACKAGE_NAME.fullmatch(value):
        _fail("Package name must use lowercase author/library identifiers", "E0503")


def _valid_semver(value, *, allow_range=False):
    if type(value) is not str:
        return False
    candidate = value
    if allow_range and candidate[:1] in ("^", "~"):
        candidate = candidate[1:]
    return bool(_SEMVER.fullmatch(candidate))


def _valid_relative_path(value):
    if type(value) is not str or not value or "\x00" in value:
        return False
    if "\\" in value or value.startswith("/"):
        return False
    windows_path = PureWindowsPath(value)
    if windows_path.is_absolute() or windows_path.drive:
        return False
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    return PurePosixPath(value).as_posix() == value


def validate_manifest(source):
    """Parse and validate a strict Thangix package manifest v1 JSON document."""
    if isinstance(source, bytes):
        if len(source) > MAX_MANIFEST_BYTES:
            _fail("Manifest exceeds the 256 KiB limit", "E0508")
        try:
            source = source.decode("utf-8")
        except UnicodeDecodeError:
            _fail("Manifest must be valid UTF-8", "E0501")
    elif type(source) is not str:
        _fail("Manifest input must be UTF-8 JSON text or bytes", "E0501")

    if len(source.encode("utf-8")) > MAX_MANIFEST_BYTES:
        _fail("Manifest exceeds the 256 KiB limit", "E0508")
    try:
        manifest = json.loads(
            source,
            object_pairs_hook=_unique_object,
            parse_constant=lambda value: _fail("Manifest contains an invalid JSON constant", "E0501"),
        )
    except ManifestValidationError:
        raise
    except (json.JSONDecodeError, RecursionError, ValueError):
        _fail("Manifest is not valid JSON", "E0501")

    if type(manifest) is not dict:
        _fail("Manifest root must be a JSON object", "E0502")
    if set(manifest) != _TOP_LEVEL_KEYS:
        _fail("Manifest has missing or unknown top-level keys", "E0502")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        _fail("Unsupported package manifest schema version", "E0502")

    _valid_package_name(manifest["name"])
    if not _valid_semver(manifest["version"]):
        _fail("Package version must be a valid semantic version", "E0503")
    if manifest["language"] != "thangix" or type(manifest["language"]) is not str:
        _fail("Package language must be 'thangix'", "E0503")

    entry = manifest["entry"]
    if not _valid_relative_path(entry):
        _fail("Package entry must be a safe relative POSIX path", "E0504")

    exports = manifest["exports"]
    if type(exports) is not list or len(exports) > MAX_EXPORTS:
        _fail("Exports must be an array of at most 256 identifiers", "E0506")
    if any(type(name) is not str or not _IDENTIFIER.fullmatch(name) for name in exports):
        _fail("Exports must contain valid identifier names", "E0506")
    if len(set(exports)) != len(exports):
        _fail("Exports must not contain duplicates", "E0506")

    dependencies = manifest["dependencies"]
    if type(dependencies) is not dict or len(dependencies) > MAX_DEPENDENCIES:
        _fail("Dependencies must be an object with at most 128 entries", "E0507")
    for name, constraint in dependencies.items():
        _valid_package_name(name)
        if not _valid_semver(constraint, allow_range=True):
            _fail("Dependency constraints must be exact, ^, or ~ semantic versions", "E0507")

    files = manifest["files"]
    if type(files) is not dict or not 1 <= len(files) <= MAX_FILES:
        _fail("Files must be an object with 1 to 1024 entries", "E0508")
    for path, digest in files.items():
        if not _valid_relative_path(path):
            _fail("Package file paths must be safe relative POSIX paths", "E0504")
        if type(digest) is not str or not _DIGEST.fullmatch(digest):
            _fail("Package file digests must use lowercase sha256 hex", "E0505")
    if entry not in files:
        _fail("Package entry must be declared in files", "E0504")

    return manifest
