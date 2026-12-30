import hashlib
import json
import unittest

from thangix.package_registry import PackageRegistryError, validate_registry_update


def manifest(name="acme/demo", version="1.0.0", exports=None):
    return {
        "schema_version": 1,
        "name": name,
        "version": version,
        "language": "thangix",
        "entry": "src/main.thx",
        "exports": ["main"] if exports is None else exports,
        "dependencies": {},
        "files": {"src/main.thx": "sha256:" + "a" * 64},
    }


def release(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return {
        "manifest": value,
        "manifest_sha256": "sha256:" + hashlib.sha256(encoded).hexdigest(),
    }


class ImmutablePackageRegistryTests(unittest.TestCase):
    def test_accepts_first_release_and_returns_canonical_copy(self):
        proposed = {"acme/demo": {"1.0.0": release(manifest())}}
        result = validate_registry_update({}, proposed)
        self.assertEqual(result, proposed)
        self.assertIsNot(result, proposed)
        self.assertIsNot(result["acme/demo"], proposed["acme/demo"])

    def test_accepts_unchanged_existing_release_and_new_version(self):
        first = release(manifest())
        second = release(manifest(version="1.1.0"))
        previous = {"acme/demo": {"1.0.0": first}}
        proposed = {"acme/demo": {"1.0.0": first, "1.1.0": second}}
        self.assertEqual(validate_registry_update(previous, proposed), proposed)

    def test_rejects_replacement_of_published_version(self):
        previous = {"acme/demo": {"1.0.0": release(manifest())}}
        changed = release(manifest(exports=["main", "extra"]))
        proposed = {"acme/demo": {"1.0.0": changed}}
        with self.assertRaises(PackageRegistryError) as caught:
            validate_registry_update(previous, proposed)
        self.assertEqual(caught.exception.code, "E0562")

    def test_rejects_removal_of_published_version(self):
        previous = {"acme/demo": {"1.0.0": release(manifest())}}
        with self.assertRaises(PackageRegistryError) as caught:
            validate_registry_update(previous, {})
        self.assertEqual(caught.exception.code, "E0562")

    def test_rejects_manifest_digest_mismatch(self):
        item = release(manifest())
        item["manifest_sha256"] = "sha256:" + "0" * 64
        with self.assertRaises(PackageRegistryError) as caught:
            validate_registry_update({}, {"acme/demo": {"1.0.0": item}})
        self.assertEqual(caught.exception.code, "E0561")

    def test_rejects_release_key_identity_mismatch(self):
        with self.assertRaises(PackageRegistryError) as caught:
            validate_registry_update({}, {"acme/demo": {"2.0.0": release(manifest())}})
        self.assertEqual(caught.exception.code, "E0560")

    def test_rejects_malformed_snapshot_shapes(self):
        for proposed in (
            [],
            {"acme/demo": []},
            {"../bad": {"1.0.0": release(manifest())}},
            {"../bad": {}},
            {"acme/demo": {}},
        ):
            with self.subTest(proposed=proposed):
                with self.assertRaises(PackageRegistryError) as caught:
                    validate_registry_update({}, proposed)
                self.assertEqual(caught.exception.code, "E0560")

    def test_rejects_too_many_release_versions(self):
        versions = {
            f"1.{minor}.0": release(manifest(version=f"1.{minor}.0"))
            for minor in range(129)
        }
        with self.assertRaises(PackageRegistryError) as caught:
            validate_registry_update({}, {"acme/demo": versions})
        self.assertEqual(caught.exception.code, "E0563")

    def test_does_not_mutate_snapshots(self):
        previous = {"acme/demo": {"1.0.0": release(manifest())}}
        proposed = {"acme/demo": {"1.0.0": release(manifest()), "1.1.0": release(manifest(version="1.1.0"))}}
        before_previous = json.loads(json.dumps(previous))
        before_proposed = json.loads(json.dumps(proposed))
        validate_registry_update(previous, proposed)
        self.assertEqual(previous, before_previous)
        self.assertEqual(proposed, before_proposed)


if __name__ == "__main__":
    unittest.main()
