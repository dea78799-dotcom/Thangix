import tempfile
import unittest
from pathlib import Path

from thangix.v08.module_loader import ModuleLoader, ModuleLoadError


class ThangixV08ModuleLoaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, relative_path, source):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def load(self, entry="main.thx"):
        return ModuleLoader(self.root).load(entry)

    def test_loads_sibling_module_and_checks_cross_module_call(self):
        self.write(
            "math.thx",
            "module math; export fn add(a: i32, b: i32) -> i32 { return a + b; }",
        )
        self.write(
            "main.thx",
            'module app; use "math.thx"::{ add }; '
            "entry fn main() -> void { const total: i32 := add(2, 3); output(total); }",
        )
        graph = self.load()
        graph.check_types()
        self.assertEqual(len(graph.modules), 2)
        self.assertEqual([unit.program.module_name for unit in graph.dependency_order],
                         ["math", "app"])

    def test_cross_module_argument_type_is_checked(self):
        self.write("math.thx", "module math; export fn square(n: i32) -> i32 { return n * n; }")
        self.write(
            "main.thx",
            'module app; use "math.thx"::{ square }; '
            "entry fn main() -> void { square(true); }",
        )
        with self.assertRaisesRegex(ModuleLoadError, "Argument 'n': expected i32, got bool"):
            self.load().check_types()

    def test_only_exported_names_can_be_imported(self):
        self.write(
            "math.thx",
            "module math; fn private_fn() -> i32 { return 1; } "
            "export fn public_fn() -> i32 { return private_fn(); }",
        )
        self.write(
            "main.thx",
            'module app; use "math.thx"::{ private_fn }; '
            "entry fn main() -> void {}",
        )
        with self.assertRaisesRegex(ModuleLoadError, "does not export 'private_fn'"):
            self.load()

    def test_imported_record_fields_are_available_to_typechecker(self):
        self.write("types.thx", "module types; export record Person { age: i32; }")
        self.write(
            "main.thx",
            'module app; use "types.thx"::{ Person }; '
            "fn get_age(person: Person) -> i32 { return person.age; } "
            "entry fn main() -> void {}",
        )
        self.load().check_types()

    def test_nested_relative_import(self):
        self.write("lib/math.thx", "module math; export fn answer() -> i32 { return 42; }")
        self.write(
            "app/main.thx",
            'module app; use "../lib/math.thx"::{ answer }; '
            "entry fn main() -> void { const n: i32 := answer(); }",
        )
        graph = self.load("app/main.thx")
        graph.check_types()
        self.assertEqual(len(graph.modules), 2)

    def test_missing_module_is_reported(self):
        self.write(
            "main.thx",
            'module app; use "missing.thx"::{ item }; entry fn main() -> void {}',
        )
        with self.assertRaisesRegex(ModuleLoadError, "Module file not found"):
            self.load()

    def test_missing_export_is_reported(self):
        self.write("lib.thx", "module lib; export fn present() -> void {}")
        self.write(
            "main.thx",
            'module app; use "lib.thx"::{ absent }; entry fn main() -> void {}',
        )
        with self.assertRaisesRegex(ModuleLoadError, "does not export 'absent'"):
            self.load()

    def test_circular_import_reports_chain(self):
        self.write("a.thx", 'module a; use "b.thx"::{ b }; export fn a_fn() -> void {}')
        self.write("b.thx", 'module b; use "a.thx"::{ a_fn }; export fn b() -> void {}')
        with self.assertRaisesRegex(ModuleLoadError, "Circular import detected.*a.thx.*b.thx.*a.thx"):
            self.load("a.thx")

    def test_duplicate_module_identity_is_rejected(self):
        self.write("lib/one.thx", "module shared; export fn one() -> void {}")
        self.write("lib/two.thx", "module shared; export fn two() -> void {}")
        self.write(
            "main.thx",
            'module app; use "lib/one.thx"::{ one }; '
            'use "lib/two.thx"::{ two }; entry fn main() -> void {}',
        )
        with self.assertRaisesRegex(ModuleLoadError, "Duplicate module identity 'shared'"):
            self.load()

    def test_duplicate_imported_name_is_rejected(self):
        self.write("one.thx", "module one; export fn item() -> void {}")
        self.write(
            "main.thx",
            'module app; use "one.thx"::{ item }; use "one.thx"::{ item }; '
            "entry fn main() -> void {}",
        )
        with self.assertRaisesRegex(ModuleLoadError, "imported name 'item' is declared more than once"):
            self.load().check_types()

    def test_import_cannot_shadow_local_declaration(self):
        self.write("one.thx", "module one; export fn value() -> i32 { return 1; }")
        self.write(
            "main.thx",
            'module app; use "one.thx"::{ value }; '
            "fn value() -> i32 { return 2; } entry fn main() -> void {}",
        )
        with self.assertRaisesRegex(ModuleLoadError, "conflicts with a local declaration"):
            self.load().check_types()

    def test_project_root_escape_is_rejected(self):
        self.write("main.thx", 'module app; use "../outside.thx"::{ item }; entry fn main() -> void {}')
        with self.assertRaisesRegex(ModuleLoadError, "escapes the project root"):
            self.load()

    def test_absolute_and_url_imports_are_rejected(self):
        for import_path in ("/tmp/external.thx", "https://example.com/mod.thx"):
            with self.subTest(import_path=import_path):
                self.write(
                    "main.thx",
                    f'module app; use "{import_path}"::{{ item }}; entry fn main() -> void {{}}',
                )
                with self.assertRaisesRegex(ModuleLoadError, "absolute paths and URL imports"):
                    self.load()


    def test_shared_dependency_is_loaded_once(self):
        self.write("common.thx", "module common; export fn base() -> i32 { return 10; }")
        self.write(
            "lib/a.thx",
            'module lib.a; use "../common.thx"::{ base }; '
            "export fn first() -> i32 { return base(); }",
        )
        self.write(
            "lib/b.thx",
            'module lib.b; use "../common.thx"::{ base }; '
            "export fn second() -> i32 { return base(); }",
        )
        self.write(
            "main.thx",
            'module app; use "lib/a.thx"::{ first }; use "lib/b.thx"::{ second }; '
            "entry fn main() -> void { output(first() + second()); }",
        )
        graph = self.load()
        graph.check_types()
        self.assertEqual(len(graph.modules), 4)
        self.assertEqual(
            sum(unit.program.module_name == "common" for unit in graph.dependency_order),
            1,
        )

    def test_entry_function_must_be_in_entry_module(self):
        self.write(
            "lib.thx",
            "module lib; entry fn library_main() -> void {} export fn util() -> void {}",
        )
        self.write(
            "main.thx",
            'module app; use "lib.thx"::{ util }; fn start() -> void {}',
        )
        with self.assertRaisesRegex(ModuleLoadError, "entry function must be declared in the entry module"):
            self.load().check_types()

    def test_lexer_errors_in_imported_files_are_wrapped(self):
        self.write("broken.thx", "module broken; @")
        self.write(
            "main.thx",
            'module app; use "broken.thx"::{ item }; entry fn main() -> void {}',
        )
        with self.assertRaisesRegex(ModuleLoadError, "Unexpected character"):
            self.load()

    def test_wrong_extension_is_rejected(self):
        self.write("lib.txt", "module lib;")
        self.write(
            "main.thx",
            'module app; use "lib.txt"::{ item }; entry fn main() -> void {}',
        )
        with self.assertRaisesRegex(ModuleLoadError, "relative .thx path"):
            self.load()

    def test_private_function_does_not_leak_into_importer(self):
        self.write(
            "lib.thx",
            "module lib; fn secret() -> i32 { return 7; } "
            "export fn visible() -> i32 { return secret(); }",
        )
        self.write(
            "main.thx",
            'module app; use "lib.thx"::{ visible }; '
            "entry fn main() -> void { secret(); }",
        )
        with self.assertRaisesRegex(ModuleLoadError, "Unknown function 'secret'"):
            self.load().check_types()


if __name__ == "__main__":
    unittest.main()
