import hashlib
import unittest

from thangix.package_registry import PackageRegistryError, verify_package_files


def manifest_for(data):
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


class PackageRegistryIntegrityTests(unittest.TestCase):
    def test_verifies_all_declared_bytes_and_returns_a_copy(self):
        source = b'print("hello")\n'
        contents = {"src/main.thx": source}
        result = verify_package_files(manifest_for(source), contents)
        self.assertEqual(result, contents)
        self.assertIsNot(result, contents)
        self.assertEqual(contents, {"src/main.thx": source})

    def test_rejects_missing_declared_file(self):
        with self.assertRaises(PackageRegistryError) as caught:
            verify_package_files(manifest_for(b"x"), {})
        self.assertEqual(caught.exception.code, "E0551")

    def test_rejects_undeclared_extra_file(self):
        source = b"x"
        with self.assertRaises(PackageRegistryError) as caught:
            verify_package_files(manifest_for(source), {
                "src/main.thx": source,
                "src/extra.thx": b"extra",
            })
        self.assertEqual(caught.exception.code, "E0551")

    def test_rejects_non_bytes_file_content(self):
        source = b"x"
        with self.assertRaises(PackageRegistryError) as caught:
            verify_package_files(manifest_for(source), {"src/main.thx": "x"})
        self.assertEqual(caught.exception.code, "E0550")

    def test_rejects_digest_mismatch(self):
        with self.assertRaises(PackageRegistryError) as caught:
            verify_package_files(manifest_for(b"expected"), {"src/main.thx": b"tampered"})
        self.assertEqual(caught.exception.code, "E0553")

    def test_rejects_file_larger_than_per_file_limit(self):
        source = b"x" * (1024 * 1024 + 1)
        with self.assertRaises(PackageRegistryError) as caught:
            verify_package_files(manifest_for(source), {"src/main.thx": source})
        self.assertEqual(caught.exception.code, "E0552")

    def test_rejects_total_package_payload_over_limit(self):
        contents = {f"src/file_{index}.thx": b"x" * (1024 * 1024) for index in range(9)}
        manifest = manifest_for(next(iter(contents.values())))
        manifest["files"] = {
            path: "sha256:" + hashlib.sha256(data).hexdigest()
            for path, data in contents.items()
        }
        manifest["entry"] = "src/file_0.thx"
        with self.assertRaises(PackageRegistryError) as caught:
            verify_package_files(manifest, contents)
        self.assertEqual(caught.exception.code, "E0552")

    def test_rejects_invalid_manifest_before_verifying_payload(self):
        with self.assertRaises(PackageRegistryError) as caught:
            verify_package_files({"name": "invalid"}, {})
        self.assertEqual(caught.exception.code, "E0550")


if __name__ == "__main__":
    unittest.main()
