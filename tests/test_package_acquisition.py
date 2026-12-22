import hashlib
import json
import unittest

from thangix.package_registry import PackageAcquisitionError, acquire_package


def make_manifest(data=b"print(1)"):
    return {
        "schema_version": 1,
        "name": "acme/demo",
        "version": "1.0.0",
        "language": "thangix",
        "entry": "src/main.thx",
        "exports": ["main"],
        "dependencies": {},
        "files": {
            "src/main.thx": "sha256:" + hashlib.sha256(data).hexdigest(),
        },
    }


def make_release(manifest):
    canonical = json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return {
        "manifest": manifest,
        "manifest_sha256": "sha256:" + hashlib.sha256(canonical).hexdigest(),
    }


def make_lockfile(manifest):
    return {
        "schema_version": 1,
        "root": {
            "name": "acme/app",
            "version": "1.0.0",
            "dependencies": {"acme/demo": "1.0.0"},
        },
        "packages": [{
            "name": manifest["name"],
            "version": manifest["version"],
            "dependencies": {},
            "files": dict(manifest["files"]),
        }],
    }


class PackageAcquisitionTests(unittest.TestCase):
    def test_accepts_registry_release_pinned_by_lockfile_and_verified_payload(self):
        source = b"print(1)"
        manifest = make_manifest(source)
        snapshot = {"acme/demo": {"1.0.0": make_release(manifest)}}
        lockfile = make_lockfile(manifest)
        payload = {"src/main.thx": source}

        result = acquire_package(snapshot, lockfile, "acme/demo", payload)

        self.assertEqual(result, {
            "name": "acme/demo",
            "version": "1.0.0",
            "manifest": manifest,
            "files": payload,
        })
        self.assertIsNot(result["files"], payload)

    def test_rejects_package_missing_from_registry(self):
        with self.assertRaises(PackageAcquisitionError) as caught:
            acquire_package({}, make_lockfile(make_manifest()), "acme/demo", {
                "src/main.thx": b"print(1)",
            })
        self.assertEqual(caught.exception.code, "E0570")

    def test_rejects_release_not_pinned_by_lockfile(self):
        manifest = make_manifest()
        lockfile = make_lockfile(manifest)
        lockfile["packages"][0]["version"] = "2.0.0"
        with self.assertRaises(PackageAcquisitionError) as caught:
            acquire_package(
                {"acme/demo": {"1.0.0": make_release(manifest)}},
                lockfile,
                "acme/demo",
                {"src/main.thx": b"print(1)"},
            )
        self.assertEqual(caught.exception.code, "E0571")

    def test_rejects_lockfile_file_digest_map_mismatch(self):
        manifest = make_manifest()
        lockfile = make_lockfile(manifest)
        lockfile["packages"][0]["files"]["src/main.thx"] = "sha256:" + "0" * 64
        with self.assertRaises(PackageAcquisitionError) as caught:
            acquire_package(
                {"acme/demo": {"1.0.0": make_release(manifest)}},
                lockfile,
                "acme/demo",
                {"src/main.thx": b"print(1)"},
            )
        self.assertEqual(caught.exception.code, "E0571")

    def test_rejects_duplicate_package_entries_in_lockfile(self):
        manifest = make_manifest()
        lockfile = make_lockfile(manifest)
        lockfile["packages"].append(dict(lockfile["packages"][0]))
        with self.assertRaises(PackageAcquisitionError) as caught:
            acquire_package(
                {"acme/demo": {"1.0.0": make_release(manifest)}},
                lockfile,
                "acme/demo",
                {"src/main.thx": b"print(1)"},
            )
        self.assertEqual(caught.exception.code, "E0571")

    def test_rejects_tampered_payload(self):
        manifest = make_manifest()
        with self.assertRaises(PackageAcquisitionError) as caught:
            acquire_package(
                {"acme/demo": {"1.0.0": make_release(manifest)}},
                make_lockfile(manifest),
                "acme/demo",
                {"src/main.thx": b"tampered"},
            )
        self.assertEqual(caught.exception.code, "E0553")

    def test_rejects_invalid_registry_manifest_digest(self):
        manifest = make_manifest()
        release = make_release(manifest)
        release["manifest_sha256"] = "sha256:" + "0" * 64
        with self.assertRaises(PackageAcquisitionError) as caught:
            acquire_package(
                {"acme/demo": {"1.0.0": release}},
                make_lockfile(manifest),
                "acme/demo",
                {"src/main.thx": b"print(1)"},
            )
        self.assertEqual(caught.exception.code, "E0561")

    def test_does_not_mutate_registry_lockfile_or_payload(self):
        manifest = make_manifest()
        snapshot = {"acme/demo": {"1.0.0": make_release(manifest)}}
        lockfile = make_lockfile(manifest)
        payload = {"src/main.thx": b"print(1)"}
        before = json.loads(json.dumps(snapshot))
        lock_before = json.loads(json.dumps(lockfile))
        payload_before = dict(payload)

        acquire_package(snapshot, lockfile, "acme/demo", payload)

        self.assertEqual(snapshot, before)
        self.assertEqual(lockfile, lock_before)
        self.assertEqual(payload, payload_before)

    def test_rejects_invalid_lockfile_shape(self):
        manifest = make_manifest()
        with self.assertRaises(PackageAcquisitionError) as caught:
            acquire_package(
                {"acme/demo": {"1.0.0": make_release(manifest)}},
                {"schema_version": 1, "packages": []},
                "acme/demo",
                {"src/main.thx": b"print(1)"},
            )
        self.assertEqual(caught.exception.code, "E0571")


if __name__ == "__main__":
    unittest.main()
