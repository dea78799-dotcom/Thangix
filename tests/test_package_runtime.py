import hashlib
import unittest

from thangix.package_runtime import (
    PackageRuntimeResolutionError,
    resolve_installed_package,
)


def package(name, version="1.0.0", dependencies=None, source=b"print(1)", exports=None):
    manifest = {
        "schema_version": 1,
        "name": name,
        "version": version,
        "language": "thangix",
        "entry": "src/main.thx",
        "exports": ["main"] if exports is None else exports,
        "dependencies": {} if dependencies is None else dependencies,
        "files": {
            "src/main.thx": "sha256:" + hashlib.sha256(source).hexdigest(),
        },
    }
    return {
        "version": version,
        "manifest": manifest,
        "files": {"src/main.thx": source},
    }


class PackageRuntimeResolverTests(unittest.TestCase):
    def test_resolves_root_and_dependencies_in_dependency_first_order(self):
        store = {
            "acme/app": package("acme/app", dependencies={"acme/lib": "^1.0.0"}),
            "acme/lib": package("acme/lib", version="1.2.0", dependencies={"acme/core": "~2.1.0"}),
            "acme/core": package("acme/core", version="2.1.4", exports=["core"]),
        }

        result = resolve_installed_package(store, "acme/app")

        self.assertEqual(
            [(item["name"], item["version"]) for item in result["modules"]],
            [("acme/core", "2.1.4"), ("acme/lib", "1.2.0"), ("acme/app", "1.0.0")],
        )
        self.assertEqual(result["root"]["entry"], "src/main.thx")
        self.assertEqual(result["root"]["exports"], ["main"])
        self.assertEqual(result["modules"][0]["exports"], ["core"])

    def test_returns_verified_file_bytes_without_mutating_store(self):
        store = {"acme/app": package("acme/app", source=b"print('safe')")}
        before = dict(store)

        result = resolve_installed_package(store, "acme/app")

        self.assertEqual(result["root"]["files"]["src/main.thx"], b"print('safe')")
        self.assertEqual(store, before)
        self.assertIsNot(result["root"]["files"], store["acme/app"]["files"])

    def test_rejects_missing_root_package(self):
        with self.assertRaises(PackageRuntimeResolutionError) as caught:
            resolve_installed_package({}, "acme/missing")
        self.assertEqual(caught.exception.code, "E0600")

    def test_rejects_missing_installed_dependency(self):
        store = {"acme/app": package("acme/app", dependencies={"acme/lib": "^1.0.0"})}
        with self.assertRaises(PackageRuntimeResolutionError) as caught:
            resolve_installed_package(store, "acme/app")
        self.assertEqual(caught.exception.code, "E0601")

    def test_rejects_incompatible_installed_dependency_version(self):
        store = {
            "acme/app": package("acme/app", dependencies={"acme/lib": "^2.0.0"}),
            "acme/lib": package("acme/lib", version="1.5.0"),
        }
        with self.assertRaises(PackageRuntimeResolutionError) as caught:
            resolve_installed_package(store, "acme/app")
        self.assertEqual(caught.exception.code, "E0602")

    def test_rejects_dependency_cycle(self):
        store = {
            "acme/app": package("acme/app", dependencies={"acme/lib": "1.0.0"}),
            "acme/lib": package("acme/lib", dependencies={"acme/app": "1.0.0"}),
        }
        with self.assertRaises(PackageRuntimeResolutionError) as caught:
            resolve_installed_package(store, "acme/app")
        self.assertEqual(caught.exception.code, "E0603")

    def test_rejects_requested_version_mismatch(self):
        store = {"acme/app": package("acme/app", version="1.0.0")}
        with self.assertRaises(PackageRuntimeResolutionError) as caught:
            resolve_installed_package(store, "acme/app", version="2.0.0")
        self.assertEqual(caught.exception.code, "E0604")

    def test_rejects_corrupt_installed_package_bytes(self):
        broken = package("acme/app")
        broken["files"]["src/main.thx"] = b"tampered"
        with self.assertRaises(PackageRuntimeResolutionError) as caught:
            resolve_installed_package({"acme/app": broken}, "acme/app")
        self.assertEqual(caught.exception.code, "E0605")

    def test_rejects_invalid_package_name(self):
        with self.assertRaises(PackageRuntimeResolutionError) as caught:
            resolve_installed_package({}, "../escape")
        self.assertEqual(caught.exception.code, "E0600")


if __name__ == "__main__":
    unittest.main()
