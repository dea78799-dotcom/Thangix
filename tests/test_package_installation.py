import hashlib
import unittest

from thangix.package_registry import (
    PackageInstallationError,
    install_acquired_packages,
)


def acquired(name="acme/demo", version="1.0.0", source=b"print(1)"):
    manifest = {
        "schema_version": 1,
        "name": name,
        "version": version,
        "language": "thangix",
        "entry": "src/main.thx",
        "exports": ["main"],
        "dependencies": {},
        "files": {
            "src/main.thx": "sha256:" + hashlib.sha256(source).hexdigest(),
        },
    }
    return {
        "name": name,
        "version": version,
        "manifest": manifest,
        "files": {"src/main.thx": source},
    }


class PackageInstallationStateTests(unittest.TestCase):
    def test_installs_verified_package_into_new_store(self):
        package = acquired()
        result = install_acquired_packages({}, [package])
        self.assertEqual(result, {
            "acme/demo": {
                "version": "1.0.0",
                "manifest": package["manifest"],
                "files": package["files"],
            }
        })

    def test_returns_a_new_store_without_mutating_existing_store(self):
        existing = {"acme/base": {
            "version": "1.0.0",
            "manifest": acquired("acme/base")["manifest"],
            "files": {"src/main.thx": b"print(1)"},
        }}
        before = dict(existing)
        result = install_acquired_packages(existing, [acquired()])
        self.assertEqual(existing, before)
        self.assertIn("acme/base", result)
        self.assertIn("acme/demo", result)
        self.assertIsNot(result, existing)

    def test_same_immutable_release_is_idempotent(self):
        package = acquired()
        store = install_acquired_packages({}, [package])
        result = install_acquired_packages(store, [package])
        self.assertEqual(result, store)

    def test_rejects_replacing_an_installed_release(self):
        old = acquired(version="1.0.0")
        store = install_acquired_packages({}, [old])
        with self.assertRaises(PackageInstallationError) as caught:
            install_acquired_packages(store, [acquired(version="2.0.0")])
        self.assertEqual(caught.exception.code, "E0581")

    def test_rejects_duplicate_package_names_in_one_batch(self):
        with self.assertRaises(PackageInstallationError) as caught:
            install_acquired_packages({}, [acquired(), acquired()])
        self.assertEqual(caught.exception.code, "E0582")

    def test_rejects_tampered_acquired_bytes(self):
        package = acquired()
        package["files"]["src/main.thx"] = b"tampered"
        with self.assertRaises(PackageInstallationError) as caught:
            install_acquired_packages({}, [package])
        self.assertEqual(caught.exception.code, "E0553")

    def test_rejects_acquisition_identity_mismatch(self):
        package = acquired()
        package["name"] = "acme/other"
        with self.assertRaises(PackageInstallationError) as caught:
            install_acquired_packages({}, [package])
        self.assertEqual(caught.exception.code, "E0580")

    def test_rejects_invalid_existing_store_without_partial_changes(self):
        store = {"acme/broken": {"version": "1.0.0"}}
        with self.assertRaises(PackageInstallationError) as caught:
            install_acquired_packages(store, [acquired()])
        self.assertEqual(caught.exception.code, "E0580")
        self.assertEqual(store, {"acme/broken": {"version": "1.0.0"}})

    def test_rejects_package_count_over_limit(self):
        with self.assertRaises(PackageInstallationError) as caught:
            install_acquired_packages({}, [acquired("acme/p" + str(i)) for i in range(257)])
        self.assertEqual(caught.exception.code, "E0582")


if __name__ == "__main__":
    unittest.main()
