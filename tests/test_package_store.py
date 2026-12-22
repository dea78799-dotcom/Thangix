import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from thangix.package_store import (
    PackageStoreError,
    load_package_store,
    save_package_store,
)


def package(name="acme/demo", version="1.0.0", source=b"print(1)"):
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
        "version": version,
        "manifest": manifest,
        "files": {"src/main.thx": source},
    }


class PersistentPackageStoreTests(unittest.TestCase):
    def test_round_trip_preserves_verified_package_bytes(self):
        store = {"acme/demo": package()}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "packages.json"
            save_package_store(path, store)
            self.assertEqual(load_package_store(path), store)

    def test_writes_deterministic_canonical_json(self):
        first = {"acme/z": package("acme/z"), "acme/a": package("acme/a")}
        second = {"acme/a": first["acme/a"], "acme/z": first["acme/z"]}
        with tempfile.TemporaryDirectory() as directory:
            one = Path(directory) / "one.json"
            two = Path(directory) / "two.json"
            save_package_store(one, first)
            save_package_store(two, second)
            self.assertEqual(one.read_bytes(), two.read_bytes())

    def test_rejects_tampered_store_without_overwriting_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "packages.json"
            path.write_bytes(b"keep-this")
            broken = package()
            broken["files"]["src/main.thx"] = b"tampered"
            with self.assertRaises(PackageStoreError):
                save_package_store(path, {"acme/demo": broken})
            self.assertEqual(path.read_bytes(), b"keep-this")

    def test_rejects_corrupt_persisted_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "packages.json"
            path.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(PackageStoreError) as caught:
                load_package_store(path)
            self.assertEqual(caught.exception.code, "E0591")

    def test_rejects_modified_persisted_package_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "packages.json"
            save_package_store(path, {"acme/demo": package()})
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["packages"][0]["files"]["src/main.thx"] = "cGFtcGVyZWQ="
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(PackageStoreError) as caught:
                load_package_store(path)
            self.assertEqual(caught.exception.code, "E0592")

    def test_rejects_symlink_target(self):
        if not hasattr(os, "symlink"):
            self.skipTest("symlinks are unavailable")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root / "real.json"
            real.write_text("keep", encoding="utf-8")
            link = root / "packages.json"
            try:
                link.symlink_to(real)
            except OSError:
                self.skipTest("symlink creation is not permitted")
            with self.assertRaises(PackageStoreError) as caught:
                save_package_store(link, {})
            self.assertEqual(caught.exception.code, "E0593")
            self.assertEqual(real.read_text(encoding="utf-8"), "keep")

    def test_rejects_missing_parent_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing" / "packages.json"
            with self.assertRaises(PackageStoreError) as caught:
                save_package_store(path, {})
            self.assertEqual(caught.exception.code, "E0590")

    def test_rejects_duplicate_json_object_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "packages.json"
            path.write_text('{"schema_version":1,"schema_version":1,"packages":[]}', encoding="utf-8")
            with self.assertRaises(PackageStoreError) as caught:
                load_package_store(path)
            self.assertEqual(caught.exception.code, "E0591")

    def test_rejects_unknown_persisted_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "packages.json"
            path.write_text('{"schema_version":2,"packages":[]}', encoding="utf-8")
            with self.assertRaises(PackageStoreError) as caught:
                load_package_store(path)
            self.assertEqual(caught.exception.code, "E0591")


if __name__ == "__main__":
    unittest.main()
