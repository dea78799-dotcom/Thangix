import json
import unittest

from thangix.package_dependencies import (
    DependencyResolutionError,
    create_lockfile,
    resolve_dependencies,
)


def package(name, version, dependencies=None):
    return {
        "schema_version": 1,
        "name": name,
        "version": version,
        "language": "thangix",
        "entry": "src/main.thx",
        "exports": ["main"],
        "dependencies": dependencies or {},
        "files": {"src/main.thx": "sha256:" + "a" * 64},
    }


class PackageDependencyPlannerTests(unittest.TestCase):
    def test_resolves_transitive_dependencies_in_dependency_first_order(self):
        root = package("root/app", "1.0.0", {"acme/ui": "^2.0.0"})
        index = {
            "acme/ui": [package("acme/ui", "2.1.0", {"acme/core": "~1.4.0"})],
            "acme/core": [
                package("acme/core", "1.4.2"),
                package("acme/core", "1.5.0"),
            ],
        }

        plan = resolve_dependencies(root, index)

        self.assertEqual(
            [(item["name"], item["version"]) for item in plan],
            [("acme/core", "1.4.2"), ("acme/ui", "2.1.0")],
        )
        self.assertEqual(plan[1]["dependencies"], {"acme/core": "1.4.2"})

    def test_selects_highest_version_satisfying_caret_range(self):
        root = package("root/app", "1.0.0", {"acme/lib": "^1.2.0"})
        index = {
            "acme/lib": [
                package("acme/lib", "2.0.0"),
                package("acme/lib", "1.9.0"),
                package("acme/lib", "1.2.0"),
            ]
        }
        self.assertEqual(resolve_dependencies(root, index)[0]["version"], "1.9.0")

    def test_patch_versions_are_compared_numerically(self):
        root = package("root/app", "1.0.0", {"acme/lib": "^1.0.0"})
        index = {
            "acme/lib": [
                package("acme/lib", "1.0.10"),
                package("acme/lib", "1.0.9"),
            ]
        }
        self.assertEqual(resolve_dependencies(root, index)[0]["version"], "1.0.10")

    def test_caret_zero_major_range_uses_semver_compatibility(self):
        root = package("root/app", "1.0.0", {"acme/lib": "^0.2.3"})
        index = {
            "acme/lib": [
                package("acme/lib", "0.3.0"),
                package("acme/lib", "0.2.9"),
                package("acme/lib", "0.2.3"),
            ]
        }
        self.assertEqual(resolve_dependencies(root, index)[0]["version"], "0.2.9")

    def test_exact_version_can_select_prerelease(self):
        root = package("root/app", "1.0.0", {"acme/lib": "1.2.0-beta.1"})
        index = {"acme/lib": [package("acme/lib", "1.2.0"), package("acme/lib", "1.2.0-beta.1")]}
        self.assertEqual(resolve_dependencies(root, index)[0]["version"], "1.2.0-beta.1")

    def test_reports_missing_dependency(self):
        root = package("root/app", "1.0.0", {"acme/missing": "^1.0.0"})
        with self.assertRaises(DependencyResolutionError) as caught:
            resolve_dependencies(root, {})
        self.assertEqual(caught.exception.code, "E0540")

    def test_reports_version_conflict_across_dependency_paths(self):
        root = package("root/app", "1.0.0", {"acme/left": "^1.0.0", "acme/right": "^1.0.0"})
        index = {
            "acme/left": [package("acme/left", "1.0.0", {"acme/shared": "^1.0.0"})],
            "acme/right": [package("acme/right", "1.0.0", {"acme/shared": "^2.0.0"})],
            "acme/shared": [package("acme/shared", "1.5.0"), package("acme/shared", "2.1.0")],
        }
        with self.assertRaises(DependencyResolutionError) as caught:
            resolve_dependencies(root, index)
        self.assertEqual(caught.exception.code, "E0541")

    def test_backtracks_to_an_older_candidate_when_newer_candidate_conflicts(self):
        root = package("root/app", "1.0.0", {"acme/plugin": "^1.0.0", "acme/host": "^2.0.0"})
        index = {
            "acme/plugin": [
                package("acme/plugin", "1.9.0", {"acme/host": "^3.0.0"}),
                package("acme/plugin", "1.4.0", {"acme/host": "^2.0.0"}),
            ],
            "acme/host": [package("acme/host", "2.5.0"), package("acme/host", "3.1.0")],
        }
        plan = resolve_dependencies(root, index)
        selected = {item["name"]: item["version"] for item in plan}
        self.assertEqual(selected, {"acme/host": "2.5.0", "acme/plugin": "1.4.0"})

    def test_reports_dependency_cycle(self):
        root = package("root/app", "1.0.0", {"acme/a": "^1.0.0"})
        index = {
            "acme/a": [package("acme/a", "1.0.0", {"acme/b": "^1.0.0"})],
            "acme/b": [package("acme/b", "1.0.0", {"acme/a": "^1.0.0"})],
        }
        with self.assertRaises(DependencyResolutionError) as caught:
            resolve_dependencies(root, index)
        self.assertEqual(caught.exception.code, "E0542")

    def test_output_is_deterministic_for_different_index_order(self):
        root = package("root/app", "1.0.0", {"acme/a": "^1.0.0", "acme/b": "^1.0.0"})
        a = package("acme/a", "1.1.0")
        b = package("acme/b", "1.2.0")
        first = resolve_dependencies(root, {"acme/a": [a], "acme/b": [b]})
        second = resolve_dependencies(root, {"acme/b": [b], "acme/a": [a]})
        self.assertEqual(first, second)

    def test_lockfile_is_canonical_and_stable(self):
        root = package("root/app", "1.0.0", {"acme/z": "^1.0.0", "acme/a": "^1.0.0"})
        index = {
            "acme/z": [package("acme/z", "1.2.0")],
            "acme/a": [package("acme/a", "1.1.0")],
        }
        plan = resolve_dependencies(root, index)
        expected = (
            '{"packages":[{"dependencies":{},"files":{"src/main.thx":"sha256:' + "a" * 64 + '"},"name":"acme/a","version":"1.1.0"},'
            '{"dependencies":{},"files":{"src/main.thx":"sha256:' + "a" * 64 + '"},"name":"acme/z","version":"1.2.0"}],'
            '"root":{"dependencies":{"acme/a":"1.1.0","acme/z":"1.2.0"},"name":"root/app","version":"1.0.0"},"schema_version":1}\n'
        )
        self.assertEqual(create_lockfile(root, plan), expected)

    def test_lockfile_rejects_plan_that_violates_root_constraint(self):
        root = package("root/app", "1.0.0", {"acme/lib": "^2.0.0"})
        plan = [{
            "name": "acme/lib",
            "version": "1.0.0",
            "dependencies": {},
            "files": {"src/main.thx": "sha256:" + "a" * 64},
        }]
        with self.assertRaises(DependencyResolutionError) as caught:
            create_lockfile(root, plan)
        self.assertEqual(caught.exception.code, "E0543")

    def test_rejects_duplicate_available_versions(self):
        root = package("root/app", "1.0.0", {"acme/lib": "^1.0.0"})
        index = {"acme/lib": [package("acme/lib", "1.0.0"), package("acme/lib", "1.0.0")]}
        with self.assertRaises(DependencyResolutionError) as caught:
            resolve_dependencies(root, index)
        self.assertEqual(caught.exception.code, "E0543")

    def test_reports_root_self_dependency_as_cycle(self):
        root = package("root/app", "1.0.0", {"root/app": "^1.0.0"})
        index = {"root/app": [package("root/app", "1.0.0")]}
        with self.assertRaises(DependencyResolutionError) as caught:
            resolve_dependencies(root, index)
        self.assertEqual(caught.exception.code, "E0542")

    def test_does_not_mutate_inputs(self):
        root = package("root/app", "1.0.0", {"acme/lib": "^1.0.0"})
        candidate = package("acme/lib", "1.1.0")
        original_root = json.loads(json.dumps(root))
        original_candidate = json.loads(json.dumps(candidate))
        resolve_dependencies(root, {"acme/lib": [candidate]})
        self.assertEqual(root, original_root)
        self.assertEqual(candidate, original_candidate)


if __name__ == "__main__":
    unittest.main()
