import json
import re
from functools import cmp_to_key

from thangix.package_manifest import ManifestValidationError, validate_manifest


MAX_INDEX_PACKAGES = 256
MAX_CANDIDATES_PER_PACKAGE = 128
MAX_RESOLVED_PACKAGES = 256
MAX_SEARCH_STEPS = 4096


_VERSION = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


class DependencyResolutionError(ValueError):
    """A stable package dependency planning failure."""

    def __init__(self, message, *, code):
        super().__init__(message)
        self.code = code
        self.hint = "Check package versions and dependency constraints, then regenerate the lockfile."


def _fail(message, code):
    raise DependencyResolutionError(message, code=code)


def _parse_version(value):
    if type(value) is not str or len(value) > 256:
        return None
    match = _VERSION.fullmatch(value)
    if not match:
        return None
    major, minor, patch, prerelease = match.groups()
    identifiers = None
    if prerelease is not None:
        identifiers = tuple(
            (0, int(part)) if part.isdigit() else (1, part)
            for part in prerelease.split(".")
        )
        if any(part.isdigit() and len(part) > 1 and part.startswith("0") for part in prerelease.split(".")):
            return None
    return (int(major), int(minor), int(patch), identifiers)


def _compare_versions(left, right):
    a = _parse_version(left)
    b = _parse_version(right)
    if a is None or b is None:
        raise ValueError("invalid semantic version")
    if a[:3] != b[:3]:
        return (a[:3] > b[:3]) - (a[:3] < b[:3])
    if a[3] is None or b[3] is None:
        if a[3] is None and b[3] is None:
            return 0
        return 1 if a[3] is None else -1
    for x, y in zip(a[3], b[3]):
        if x == y:
            continue
        if x[0] != y[0]:
            return 1 if x[0] == 1 else -1
        return (x[1] > y[1]) - (x[1] < y[1])
    return (len(a[3]) > len(b[3])) - (len(a[3]) < len(b[3]))


def _satisfies(version, constraint):
    if type(constraint) is not str:
        return False
    if constraint[:1] not in ("^", "~"):
        return version == constraint
    base_text = constraint[1:]
    base = _parse_version(base_text)
    candidate = _parse_version(version)
    if base is None or candidate is None or candidate[3] is not None or base[3] is not None:
        return False
    if _compare_versions(version, base_text) < 0:
        return False
    major, minor, patch = base[:3]
    if constraint.startswith("~"):
        upper = (major, minor + 1, 0)
    elif major > 0:
        upper = (major + 1, 0, 0)
    elif minor > 0:
        upper = (0, minor + 1, 0)
    else:
        upper = (0, 0, patch + 1)
    return candidate[:3] < upper


def _validate_package(manifest):
    try:
        return validate_manifest(json.dumps(manifest, separators=(",", ":")))
    except (ManifestValidationError, TypeError, ValueError) as exc:
        _fail("Package index contains an invalid manifest", "E0543")


def _has_cycle(graph):
    state = {}
    def visit(name):
        status = state.get(name, 0)
        if status == 1:
            return True
        if status == 2:
            return False
        state[name] = 1
        for dependency in sorted(graph.get(name, ())):
            if visit(dependency):
                return True
        state[name] = 2
        return False

    return any(visit(name) for name in sorted(graph) if state.get(name, 0) == 0)


def _dependency_order(root_name, root_manifest, selected):
    graph = {root_name: set(root_manifest["dependencies"])}
    for name, manifest in selected.items():
        graph[name] = set(manifest["dependencies"])
    if _has_cycle(graph):
        return None

    ordered = []
    visited = set()

    def visit(name):
        if name in visited:
            return
        visited.add(name)
        for dependency in sorted(graph.get(name, ())):
            visit(dependency)
        if name != root_name:
            ordered.append(name)

    visit(root_name)
    return ordered


def resolve_dependencies(root_manifest, package_index):
    """Resolve a package graph deterministically; return dependencies before dependents.

    package_index maps package names to candidate manifest dictionaries. Only exact,
    caret (^) and tilde (~) semantic-version constraints are supported.
    """
    root = _validate_package(root_manifest)
    if type(package_index) is not dict or len(package_index) > MAX_INDEX_PACKAGES:
        _fail("Package index must be an object with at most 1024 package names", "E0543")

    root_name = root["name"]
    if root_name in root["dependencies"]:
        _fail("Package dependency graph contains a cycle", "E0542")
    candidates = {}
    for name, manifests in package_index.items():
        if (
            type(name) is not str
            or type(manifests) not in (list, tuple)
            or len(manifests) > MAX_CANDIDATES_PER_PACKAGE
        ):
            _fail("Package index entries must contain at most 128 candidate manifests", "E0543")
        validated = [_validate_package(item) for item in manifests]
        if any(item["name"] != name for item in validated):
            _fail("Package index key does not match a candidate package name", "E0543")
        versions = [item["version"] for item in validated]
        if len(set(versions)) != len(versions):
            _fail("Package index contains duplicate package versions", "E0543")
        candidates[name] = sorted(
            validated,
            key=cmp_to_key(lambda left, right: _compare_versions(left["version"], right["version"])),
            reverse=True,
        )

    initial = {name: [constraint] for name, constraint in root["dependencies"].items()}
    failures = set()
    search_steps = 0

    def search(constraints, selected):
        nonlocal search_steps
        search_steps += 1
        if search_steps > MAX_SEARCH_STEPS:
            _fail("Dependency resolution exceeded the 4096-step search limit", "E0544")
        if len(constraints) > MAX_RESOLVED_PACKAGES or len(selected) > MAX_RESOLVED_PACKAGES:
            _fail("Dependency graph exceeds the 256-package resolution limit", "E0544")
        for name, manifest in selected.items():
            if not all(_satisfies(manifest["version"], item) for item in constraints.get(name, ())):
                failures.add("conflict")
                return None

        unresolved = sorted(set(constraints) - set(selected))
        if not unresolved:
            if root_name in selected:
                failures.add("cycle")
                return None
            if _dependency_order(root_name, root, selected) is None:
                failures.add("cycle")
                return None
            return selected

        name = unresolved[0]
        available = candidates.get(name, ())
        if not available:
            failures.add("missing")
            return None
        compatible = [
            item for item in available
            if all(_satisfies(item["version"], constraint) for constraint in constraints[name])
        ]
        if not compatible:
            failures.add("conflict")
            return None

        for candidate in compatible:
            next_selected = dict(selected)
            next_selected[name] = candidate
            next_constraints = {key: list(value) for key, value in constraints.items()}
            for dependency, constraint in candidate["dependencies"].items():
                next_constraints.setdefault(dependency, []).append(constraint)
            result = search(next_constraints, next_selected)
            if result is not None:
                return result
        return None

    selected = search(initial, {})
    if selected is None:
        if failures == {"cycle"}:
            _fail("Package dependency graph contains a cycle", "E0542")
        if "conflict" in failures:
            _fail("Package dependency version constraints cannot be satisfied together", "E0541")
        _fail("A required package or compatible version is unavailable", "E0540")

    order = _dependency_order(root_name, root, selected)
    return [
        {
            "name": name,
            "version": selected[name]["version"],
            "dependencies": {
                dependency: selected[dependency]["version"]
                for dependency in sorted(selected[name]["dependencies"])
            },
            "files": dict(sorted(selected[name]["files"].items())),
        }
        for name in order
    ]


def create_lockfile(root_manifest, plan):
    """Return a canonical UTF-8 lockfile JSON string for a resolved package plan."""
    root = _validate_package(root_manifest)
    if type(plan) not in (list, tuple):
        _fail("Resolved dependency plan must be a list", "E0543")
    packages = []
    seen = set()
    for item in plan:
        if type(item) is not dict or set(item) != {"name", "version", "dependencies", "files"}:
            _fail("Resolved dependency plan contains an invalid package record", "E0543")
        name = item["name"]
        version = item["version"]
        if type(name) is not str or type(version) is not str or name in seen or _parse_version(version) is None:
            _fail("Resolved dependency plan contains an invalid or duplicate package", "E0543")
        if type(item["dependencies"]) is not dict or type(item["files"]) is not dict:
            _fail("Resolved package dependencies and files must be objects", "E0543")
        try:
            _validate_package({
                "schema_version": 1,
                "name": name,
                "version": version,
                "language": "thangix",
                "entry": next(iter(item["files"])),
                "exports": [],
                "dependencies": item["dependencies"],
                "files": item["files"],
            })
        except (StopIteration, TypeError):
            _fail("Resolved package files are invalid or empty", "E0543")
        seen.add(name)
        packages.append({
            "name": name,
            "version": version,
            "dependencies": dict(sorted(item["dependencies"].items())),
            "files": dict(sorted(item["files"].items())),
        })
    packages.sort(key=lambda item: item["name"])
    selected_versions = {item["name"]: item["version"] for item in packages}
    direct_dependencies = {}
    graph = {root["name"]: set(root["dependencies"])}
    for item in packages:
        graph[item["name"]] = set(item["dependencies"])
        for dependency, version in item["dependencies"].items():
            if selected_versions.get(dependency) != version:
                _fail("Resolved package dependency does not match the selected version", "E0543")
    for name, constraint in root["dependencies"].items():
        version = selected_versions.get(name)
        if version is None or not _satisfies(version, constraint):
            _fail("Resolved plan is missing a compatible direct root dependency", "E0543")
        direct_dependencies[name] = version
    if _has_cycle(graph):
        _fail("Resolved dependency plan contains a cycle", "E0543")
    lockfile = {
        "schema_version": 1,
        "root": {
            "name": root["name"],
            "version": root["version"],
            "dependencies": dict(sorted(direct_dependencies.items())),
        },
        "packages": packages,
    }
    return json.dumps(lockfile, sort_keys=True, separators=(",", ":")) + "\n"
