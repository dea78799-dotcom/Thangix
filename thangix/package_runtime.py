"""Resolve immutable installed packages into a deterministic runtime load plan."""

import re

from thangix.package_dependencies import (
    DependencyResolutionError,
    resolve_dependencies,
)
from thangix.package_registry import (
    PackageRegistryError,
    install_acquired_packages,
)


_PACKAGE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}/[a-z0-9][a-z0-9._-]{0,63}$")


class PackageRuntimeResolutionError(ValueError):
    """A stable failure while resolving installed packages for a runtime host."""

    def __init__(self, message, *, code):
        super().__init__(message)
        self.code = code
        self.hint = "Check the installed package store and dependency versions."


def _fail(message, code):
    raise PackageRuntimeResolutionError(message, code=code)


def _runtime_module(name, record, selected_versions):
    manifest = record["manifest"]
    dependencies = {}
    for dependency, constraint in sorted(manifest["dependencies"].items()):
        selected = selected_versions.get(dependency)
        if selected is None:
            _fail("Installed package dependency is missing", "E0601")
        dependencies[dependency] = selected

    return {
        "name": name,
        "version": record["version"],
        "entry": manifest["entry"],
        "exports": list(manifest["exports"]),
        "dependencies": dependencies,
        "files": dict(sorted(record["files"].items())),
    }


def resolve_installed_package(installed_store, package_name, version=None):
    """Resolve one installed package and its complete dependency closure.

    Returns a deterministic dependency-first module list followed by the root.
    Package file bytes are revalidated before being exposed to the host. This
    function does not parse, import, or execute package source code.
    """
    if type(package_name) is not str or not _PACKAGE_NAME.fullmatch(package_name):
        _fail("Requested package name is invalid", "E0600")
    if version is not None and type(version) is not str:
        _fail("Requested package version must be text", "E0604")

    if type(installed_store) is not dict:
        _fail("Installed package store must be an object", "E0605")

    acquired = []
    for name, record in installed_store.items():
        if (
            type(name) is not str
            or type(record) is not dict
            or set(record) != {"version", "manifest", "files"}
        ):
            _fail("Installed package store contains an invalid record", "E0605")
        acquired.append({
            "name": name,
            "version": record["version"],
            "manifest": record["manifest"],
            "files": record["files"],
        })

    try:
        normalized = install_acquired_packages({}, acquired)
    except PackageRegistryError as exc:
        raise PackageRuntimeResolutionError(
            "Installed package store failed integrity validation",
            code="E0605",
        ) from exc

    root_record = normalized.get(package_name)
    if root_record is None:
        _fail("Requested package is not installed", "E0600")
    if version is not None and root_record["version"] != version:
        _fail("Installed package version does not match the requested version", "E0604")

    package_index = {
        name: [record["manifest"]]
        for name, record in normalized.items()
    }
    try:
        plan = resolve_dependencies(root_record["manifest"], package_index)
    except DependencyResolutionError as exc:
        if exc.code == "E0540":
            code = "E0601"
        elif exc.code == "E0541":
            code = "E0602"
        elif exc.code == "E0542":
            code = "E0603"
        else:
            code = "E0605"
        raise PackageRuntimeResolutionError(
            "Installed package dependency graph cannot be resolved",
            code=code,
        ) from exc

    selected_versions = {
        item["name"]: item["version"]
        for item in plan
    }
    selected_versions[package_name] = root_record["version"]

    modules = [
        _runtime_module(item["name"], normalized[item["name"]], selected_versions)
        for item in plan
    ]
    root = _runtime_module(package_name, root_record, selected_versions)
    modules.append(root)

    return {
        "root": root,
        "modules": modules,
    }
