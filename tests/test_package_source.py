import hashlib
import unittest

from thangix.package_source import (
    PackageSourceCompilationError,
    compile_package_sources,
)


def make_package(sources, *, entry="src/main.thx", exports=None):
    files = dict(sources)
    if exports is None:
        exports = ["add"]
    manifest = {
        "schema_version": 1,
        "name": "acme/calculator",
        "version": "1.0.0",
        "language": "thangix",
        "entry": entry,
        "exports": list(exports),
        "dependencies": {},
        "files": {
            path: "sha256:" + hashlib.sha256(content).hexdigest()
            for path, content in files.items()
        },
    }
    return manifest, files


class PackageSourceCompilerTests(unittest.TestCase):
    def test_parses_entry_and_support_sources_without_executing_them(self):
        manifest, files = make_package({
            "src/main.thx": b"fn add(a, b) { return a + b }\nstruct Pair { left right }",
            "src/internal.thx": b"let internal_value = 42",
        }, exports=["add", "Pair"])

        result = compile_package_sources(manifest, files)

        self.assertEqual(result.name, "acme/calculator")
        self.assertEqual(result.version, "1.0.0")
        self.assertEqual(result.entry_path, "src/main.thx")
        self.assertEqual(set(result.sources), set(files))
        self.assertEqual(set(result.exports), {"add", "Pair"})
        self.assertEqual(result.imports, ())
        self.assertEqual(result.sources["src/internal.thx"].statements[0].statement.name, "internal_value")

    def test_accepts_standard_library_imports(self):
        manifest, files = make_package({
            "src/main.thx": b"import math\nfn area(radius) { return math.pi * radius * radius }",
        }, exports=["area"])

        result = compile_package_sources(manifest, files)

        self.assertEqual(result.imports, ("math",))

    def test_exports_top_level_functions_structs_and_let_bindings(self):
        manifest, files = make_package({
            "src/main.thx": b"fn run() { return 1 }\nstruct Config { value }\nlet VERSION = \"1.0\"",
        }, exports=["run", "Config", "VERSION"])

        result = compile_package_sources(manifest, files)

        self.assertEqual(set(result.exports), {"run", "Config", "VERSION"})

    def test_rejects_export_not_declared_in_entry(self):
        manifest, files = make_package({
            "src/main.thx": b"fn run() { return 1 }",
            "src/internal.thx": b"fn helper() { return 2 }",
        }, exports=["helper"])

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)
        self.assertEqual(caught.exception.code, "E0624")

    def test_rejects_duplicate_top_level_declarations(self):
        manifest, files = make_package({
            "src/main.thx": b"fn run() { return 1 }\nlet run = 2",
        }, exports=["run"])

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)
        self.assertEqual(caught.exception.code, "E0625")

    def test_rejects_invalid_source_syntax_with_file_location(self):
        manifest, files = make_package({
            "src/main.thx": b"fn broken( {",
        }, exports=[])

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)
        self.assertEqual(caught.exception.code, "E0623")
        self.assertEqual(caught.exception.path, "src/main.thx")
        self.assertIsNotNone(caught.exception.line)

    def test_rejects_non_utf8_source(self):
        manifest, files = make_package({
            "src/main.thx": b"fn run() { return 1 }\xff",
        }, exports=["run"])

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)
        self.assertEqual(caught.exception.code, "E0622")

    def test_rejects_payload_digest_mismatch(self):
        manifest, files = make_package({"src/main.thx": b"fn run() { return 1 }"}, exports=["run"])
        files["src/main.thx"] = b"fn run() { return 2 }"

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)
        self.assertEqual(caught.exception.code, "E0621")

    def test_rejects_extra_or_missing_files(self):
        manifest, files = make_package({"src/main.thx": b"fn run() { return 1 }"}, exports=["run"])
        for payload in ({"src/main.thx": files["src/main.thx"], "extra.thx": b""}, {}):
            with self.subTest(payload=payload):
                with self.assertRaises(PackageSourceCompilationError) as caught:
                    compile_package_sources(manifest, payload)
                self.assertEqual(caught.exception.code, "E0620")

    def test_rejects_non_thangix_entry(self):
        manifest, files = make_package({"src/main.py": b"print(1)"}, entry="src/main.py", exports=[])

        with self.assertRaises(PackageSourceCompilationError) as caught:
            compile_package_sources(manifest, files)
        self.assertEqual(caught.exception.code, "E0620")

    def test_compilation_result_mappings_are_read_only(self):
        manifest, files = make_package({"src/main.thx": b"fn run() { return 1 }"}, exports=["run"])

        result = compile_package_sources(manifest, files)

        with self.assertRaises(TypeError):
            result.exports["other"] = None
        with self.assertRaises(TypeError):
            result.sources["other.thx"] = None


if __name__ == "__main__":
    unittest.main()
