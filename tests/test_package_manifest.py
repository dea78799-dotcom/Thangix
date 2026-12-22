import json
import unittest

from thangix.package_manifest import ManifestValidationError, validate_manifest


def valid_manifest():
    return {
        "schema_version": 1,
        "name": "author/library",
        "version": "1.2.3",
        "language": "thangix",
        "entry": "src/main.thx",
        "exports": ["format", "VERSION"],
        "dependencies": {"author/text": "^1.1.0"},
        "files": {"src/main.thx": "sha256:" + "a" * 64},
    }


class PackageManifestTests(unittest.TestCase):
    def validate(self, value):
        return validate_manifest(json.dumps(value))

    def test_accepts_valid_manifest_and_returns_normalized_data(self):
        manifest = valid_manifest()
        self.assertEqual(self.validate(manifest), manifest)

    def test_rejects_malformed_json(self):
        with self.assertRaises(ManifestValidationError):
            validate_manifest('{"schema_version":')

    def test_rejects_duplicate_json_keys(self):
        source = '{"schema_version":1,"schema_version":1}'
        with self.assertRaises(ManifestValidationError):
            validate_manifest(source)

    def test_rejects_non_object_root(self):
        with self.assertRaises(ManifestValidationError):
            validate_manifest("[]")

    def test_rejects_unknown_and_missing_top_level_keys(self):
        manifest = valid_manifest()
        manifest["unexpected"] = True
        with self.assertRaises(ManifestValidationError):
            self.validate(manifest)
        manifest = valid_manifest()
        del manifest["entry"]
        with self.assertRaises(ManifestValidationError):
            self.validate(manifest)

    def test_rejects_boolean_schema_version(self):
        manifest = valid_manifest()
        manifest["schema_version"] = True
        with self.assertRaises(ManifestValidationError):
            self.validate(manifest)

    def test_rejects_invalid_package_identity_and_semver(self):
        for field, value in (
            ("name", "../library"),
            ("name", "Author/library"),
            ("version", "1.2"),
            ("version", "01.2.3"),
            ("version", "1.2.3-"),
        ):
            with self.subTest(field=field, value=value):
                manifest = valid_manifest()
                manifest[field] = value
                with self.assertRaises(ManifestValidationError):
                    self.validate(manifest)

    def test_rejects_unsupported_language(self):
        manifest = valid_manifest()
        manifest["language"] = "python"
        with self.assertRaises(ManifestValidationError):
            self.validate(manifest)

    def test_rejects_unsafe_file_paths(self):
        for path in (
            "../outside.thx",
            "src/../../outside.thx",
            "/etc/passwd",
            "C:/outside.thx",
            "C:outside.thx",
            r"src\\main.thx",
            "src//main.thx",
            "src/./main.thx",
            "src/\x00main.thx",
        ):
            with self.subTest(path=path):
                manifest = valid_manifest()
                manifest["entry"] = path
                manifest["files"] = {path: "sha256:" + "a" * 64}
                with self.assertRaises(ManifestValidationError):
                    self.validate(manifest)

    def test_requires_entry_to_be_declared_in_files(self):
        manifest = valid_manifest()
        manifest["entry"] = "src/other.thx"
        with self.assertRaises(ManifestValidationError):
            self.validate(manifest)

    def test_rejects_malformed_file_digest(self):
        for digest in ("sha256:" + "A" * 64, "sha256:" + "a" * 63, "md5:" + "a" * 64):
            with self.subTest(digest=digest):
                manifest = valid_manifest()
                manifest["files"]["src/main.thx"] = digest
                with self.assertRaises(ManifestValidationError):
                    self.validate(manifest)

    def test_rejects_duplicate_or_invalid_exports(self):
        for exports in (["format", "format"], ["bad-name"], [""], [1]):
            with self.subTest(exports=exports):
                manifest = valid_manifest()
                manifest["exports"] = exports
                with self.assertRaises(ManifestValidationError):
                    self.validate(manifest)

    def test_rejects_invalid_dependency_names_and_ranges(self):
        for name, constraint in (("../text", "^1.0.0"), ("author/text", "latest"), ("author/text", "1.2")):
            with self.subTest(name=name, constraint=constraint):
                manifest = valid_manifest()
                manifest["dependencies"] = {name: constraint}
                with self.assertRaises(ManifestValidationError):
                    self.validate(manifest)

    def test_rejects_non_string_collections(self):
        for field, value in (("exports", "format"), ("dependencies", []), ("files", [])):
            with self.subTest(field=field):
                manifest = valid_manifest()
                manifest[field] = value
                with self.assertRaises(ManifestValidationError):
                    self.validate(manifest)


if __name__ == "__main__":
    unittest.main()
