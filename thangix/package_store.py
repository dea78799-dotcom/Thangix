"""Bounded, atomic persistence for the local Thangix package store."""

import base64
import binascii
import json
import os
import stat
import tempfile

from thangix.package_registry import (
    PackageRegistryError,
    install_acquired_packages,
)


MAX_PACKAGE_STORE_BYTES = 64 * 1024 * 1024
_PACKAGE_STORE_SCHEMA_VERSION = 1


class PackageStoreError(PackageRegistryError):
    """A stable failure while reading or writing the persistent package store."""


def _fail(message, code):
    raise PackageStoreError(message, code=code)


def _validated_store(installed_store):
    if type(installed_store) is not dict:
        _fail("Installed package store must be an object", "E0592")

    acquired = []
    for name, record in installed_store.items():
        if (
            type(name) is not str
            or type(record) is not dict
            or set(record) != {"version", "manifest", "files"}
        ):
            _fail("Installed package store contains an invalid record", "E0592")
        acquired.append({
            "name": name,
            "version": record["version"],
            "manifest": record["manifest"],
            "files": record["files"],
        })

    try:
        normalized = install_acquired_packages({}, acquired)
    except PackageRegistryError as exc:
        raise PackageStoreError(str(exc), code="E0592") from exc
    return normalized


def _encode_store(installed_store):
    normalized = _validated_store(installed_store)
    packages = []
    for name, record in normalized.items():
        packages.append({
            "name": name,
            "version": record["version"],
            "manifest": record["manifest"],
            "files": {
                path: base64.b64encode(content).decode("ascii")
                for path, content in sorted(record["files"].items())
            },
        })

    document = {
        "schema_version": _PACKAGE_STORE_SCHEMA_VERSION,
        "packages": packages,
    }
    try:
        encoded = json.dumps(
            document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise PackageStoreError("Package store cannot be encoded", code="E0592") from exc

    if len(encoded) > MAX_PACKAGE_STORE_BYTES:
        _fail("Persistent package store exceeds the 64 MiB limit", "E0594")
    return encoded


def _store_path(path):
    try:
        raw = os.fspath(path)
    except TypeError as exc:
        raise PackageStoreError("Package store path must be path-like", code="E0590") from exc
    if type(raw) is not str or not raw:
        _fail("Package store path must be a non-empty text path", "E0590")
    absolute = os.path.abspath(raw)
    parent = os.path.dirname(absolute)
    try:
        parent_info = os.lstat(parent)
    except OSError as exc:
        raise PackageStoreError("Package store parent directory must already exist", code="E0590") from exc
    if stat.S_ISLNK(parent_info.st_mode) or not stat.S_ISDIR(parent_info.st_mode):
        _fail("Package store parent must be a real directory", "E0593")
    try:
        target_info = os.lstat(absolute)
    except FileNotFoundError:
        target_info = None
    except OSError as exc:
        raise PackageStoreError("Package store target cannot be inspected", code="E0590") from exc
    if target_info is not None and (
        stat.S_ISLNK(target_info.st_mode) or not stat.S_ISREG(target_info.st_mode)
    ):
        _fail("Package store target must be a regular non-symlink file", "E0593")
    return absolute, parent


def save_package_store(path, installed_store):
    """Atomically persist a verified store to one JSON file.

    The parent directory must already exist and be trusted by the caller.
    A temporary file is created in that directory and atomically replaced into
    place. Concurrent writers are not serialized; callers must coordinate them.
    """
    encoded = _encode_store(installed_store)
    target, parent = _store_path(path)
    temporary = None
    try:
        descriptor, temporary = tempfile.mkstemp(
            prefix=".thangix-package-store-", suffix=".tmp", dir=parent
        )
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        temporary = None

        if os.name == "posix":
            directory_fd = os.open(parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except PackageStoreError:
        raise
    except OSError as exc:
        raise PackageStoreError("Atomic package store write failed", code="E0590") from exc
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def load_package_store(path):
    """Load, decode, and revalidate a persistent package store."""
    target, _ = _store_path(path)
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(target, flags)
        with os.fdopen(descriptor, "rb") as stream:
            raw = stream.read(MAX_PACKAGE_STORE_BYTES + 1)
    except OSError as exc:
        raise PackageStoreError("Persistent package store cannot be read", code="E0590") from exc

    if len(raw) > MAX_PACKAGE_STORE_BYTES:
        _fail("Persistent package store exceeds the 64 MiB limit", "E0594")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json_object)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise PackageStoreError("Persistent package store is not valid UTF-8 JSON", code="E0591") from exc

    if (
        type(document) is not dict
        or set(document) != {"schema_version", "packages"}
        or type(document["schema_version"]) is not int
        or document["schema_version"] != _PACKAGE_STORE_SCHEMA_VERSION
        or type(document["packages"]) is not list
        or len(document["packages"]) > 256
    ):
        _fail("Persistent package store has an unsupported or invalid schema", "E0591")

    acquired = []
    seen = set()
    for item in document["packages"]:
        if (
            type(item) is not dict
            or set(item) != {"name", "version", "manifest", "files"}
            or type(item["name"]) is not str
            or type(item["version"]) is not str
            or type(item["files"]) is not dict
        ):
            _fail("Persistent package record has an invalid shape", "E0591")
        if item["name"] in seen:
            _fail("Persistent package store contains duplicate package names", "E0591")
        seen.add(item["name"])

        files = {}
        for package_path, encoded in item["files"].items():
            if type(package_path) is not str or type(encoded) is not str:
                _fail("Persistent package file entry has an invalid shape", "E0591")
            try:
                files[package_path] = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise PackageStoreError("Persistent package file is not valid base64", code="E0591") from exc

        acquired.append({
            "name": item["name"],
            "version": item["version"],
            "manifest": item["manifest"],
            "files": files,
        })

    try:
        return install_acquired_packages({}, acquired)
    except PackageRegistryError as exc:
        raise PackageStoreError(str(exc), code="E0592") from exc
