import json
import tempfile
import unittest
from pathlib import Path

from thangix.cli import run_source
from thangix.runtime import RuntimeErrorThangix
from thangix.stdlib import StandardLibraryError
from thangix.stdlib_right import MockPermissionBackend, PERMISSIONS


class RightStandardLibraryTests(unittest.TestCase):
    def execute(self, source, directory=None, output=None, permission_backend=None):
        messages = [] if output is None else output
        run_source(
            source,
            messages.append if output is None else output,
            file_root=directory,
            permission_backend=permission_backend,
        )
        return messages

    def test_status_defaults_to_prompt_and_request_becomes_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            output = self.execute(
                'import right\nprint(right.status("camera"))\n'
                'let result = right.request("camera", "Take a photo.")\n'
                'print(result["status"])\nprint(result["granted"])',
                directory,
            )
            self.assertEqual(output[0:3], ["prompt", "pending", "false"])
            self.assertIn("Permission: camera", output[-1])
            self.assertIn("No operating-system permission was granted", output[-1])

    def test_pending_state_persists_inside_reserved_sandbox_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            self.execute('import right\nright.request("camera")', directory)
            output = self.execute('import right\nprint(right.status("camera"))', directory)
            self.assertEqual(output, ["pending"])
            state = Path(directory) / ".thangix_data" / ".thangix_system" / "right_permissions.json"
            self.assertTrue(state.is_file())
            self.assertEqual(json.loads(state.read_text(encoding="utf-8")), {"camera": "pending"})

    def test_persisted_grant_is_never_trusted_in_headless_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory) / ".thangix_data" / ".thangix_system"
            state_dir.mkdir(parents=True)
            (state_dir / "right_permissions.json").write_text('{"camera":"granted"}', encoding="utf-8")
            self.assertEqual(self.execute('import right\nprint(right.status("camera"))', directory), ["prompt"])

    def test_file_module_cannot_read_reserved_permission_state(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute('import file\nfile.read_text(".thangix_system/right_permissions.json")', directory)
            self.assertEqual(caught.exception.code, "E3007")
            self.assertTrue(caught.exception.hint)

    def test_file_module_cannot_read_case_variant_reserved_state_path(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute('import file\nfile.exists(".THANGIX_SYSTEM/right_permissions.json")', directory)
        self.assertEqual(caught.exception.code, "E3007")

    def test_request_many_validates_all_names_before_side_effects(self):
        backend = MockPermissionBackend()
        with self.assertRaises(StandardLibraryError) as caught:
            backend.request_many(["camera", "not_a_permission"])
        self.assertEqual(caught.exception.code, "E3004")
        self.assertEqual(backend.status("camera"), "prompt")

    def test_list_returns_every_supported_permission(self):
        output = self.execute('import right\nprint(len(right.list()))')
        self.assertEqual(output, [str(len(PERMISSIONS))])

    def test_request_many_returns_pending_results(self):
        with tempfile.TemporaryDirectory() as directory:
            output = self.execute(
                'import right\nlet results = right.request_many(["camera", "gamepad"], "Game setup")\n'
                'print(len(results))\nprint(results[0]["status"])',
                directory,
            )
            self.assertEqual(output[-2:], ["2", "pending"])

    def test_mock_backend_can_grant_deny_block_revoke_and_reset(self):
        backend = MockPermissionBackend()
        backend.set_status("camera", "granted")
        self.assertEqual(backend.status("camera"), "granted")
        backend.revoke("camera")
        self.assertEqual(backend.status("camera"), "denied")
        backend.set_status("location", "blocked")
        self.assertEqual(backend.status("location"), "blocked")
        backend.reset("location")
        self.assertEqual(backend.status("location"), "prompt")
        backend.reset()
        self.assertEqual(backend.status("camera"), "prompt")

    def test_mock_backend_can_drive_thangix_permission_checks(self):
        backend = MockPermissionBackend()
        backend.set_status("gamepad", "granted")
        output = self.execute(
            'import right\nif right.check("gamepad") == "granted" {\n'
            'print("gamepad-ready")\n} else {\nprint("blocked")\n}',
            permission_backend=backend,
        )
        self.assertEqual(output, ["gamepad-ready"])
        backend.revoke("gamepad")
        output = self.execute(
            'import right\nprint(right.status("gamepad"))',
            permission_backend=backend,
        )
        self.assertEqual(output, ["denied"])

    def test_mock_backend_never_persists_test_decisions(self):
        with tempfile.TemporaryDirectory() as directory:
            backend = MockPermissionBackend(file_root=directory)
            backend.set_status("camera", "granted")
            backend.request("camera")
            self.assertFalse((Path(directory) / ".thangix_data").exists())

    def test_blocked_permission_stays_blocked_when_requested(self):
        backend = MockPermissionBackend()
        backend.set_status("camera", "blocked")
        result = backend.request("camera")
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["granted"])

    def test_unknown_function_has_e3001_and_source_location(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import right\nright.ask()")
        self.assertEqual(caught.exception.code, "E3001")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_wrong_arity_has_e3002(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import right\nright.status()")
        self.assertEqual(caught.exception.code, "E3002")
        self.assertTrue(caught.exception.hint)
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_wrong_type_has_e3003(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute("import right\nright.status(7)")
        self.assertEqual(caught.exception.code, "E3003")
        self.assertTrue(caught.exception.hint)

    def test_unknown_permission_has_e3004(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import right\nright.status("root_access")')
        self.assertEqual(caught.exception.code, "E3004")
        self.assertTrue(caught.exception.hint)

    def test_output_failure_has_e3005(self):
        def fail_output(_message):
            raise OSError("closed")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute('import right\nright.request("camera")', directory, output=fail_output)
        self.assertEqual(caught.exception.code, "E3005")
        self.assertTrue(caught.exception.hint)

    def test_corrupt_permission_state_has_e3006(self):
        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory) / ".thangix_data" / ".thangix_system"
            state_dir.mkdir(parents=True)
            (state_dir / "right_permissions.json").write_text("{broken", encoding="utf-8")
            with self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute('import right\nright.status("camera")', directory)
        self.assertEqual(caught.exception.code, "E3006")
        self.assertTrue(caught.exception.hint)

    def test_symlinked_sandbox_state_directory_has_e3007(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root = Path(directory)
            try:
                (root / ".thangix_data").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symbolic links are unavailable on this platform")
            with self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute('import right\nright.status("camera")', directory)
        self.assertEqual(caught.exception.code, "E3007")
        self.assertTrue(caught.exception.hint)

    def test_state_read_failure_has_e3008(self):
        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory) / ".thangix_data" / ".thangix_system"
            state_dir.mkdir(parents=True)
            (state_dir / "right_permissions.json").mkdir()
            with self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute('import right\nright.status("camera")', directory)
        self.assertEqual(caught.exception.code, "E3008")
        self.assertTrue(caught.exception.hint)

    def test_rationale_limit_has_e3009(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeErrorThangix) as caught:
                self.execute('import right\nright.request("camera", "' + ("x" * 257) + '")', directory)
        self.assertEqual(caught.exception.code, "E3009")
        self.assertTrue(caught.exception.hint)

    def test_mode_member_is_headless(self):
        self.assertEqual(self.execute("import right\nprint(right.mode)"), ["headless"])

    def test_right_example_runs(self):
        source = Path("examples/right_permissions.thx").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            output = self.execute(source, directory)
        self.assertTrue(any("Game paused" in line for line in output))
        self.assertTrue(any("Permission request results" in line for line in output))


if __name__ == "__main__":
    unittest.main()
