import unittest

from thangix.cli import run_source
from thangix.host_bridge import HostBridge
from thangix.runtime import RuntimeErrorThangix


class FakeHostAdapter:
    def __init__(self):
        self.calls = []

    def invoke(self, operation, payload):
        self.calls.append((operation, payload))
        if operation == "web.create":
            return "web-1"
        if operation == "gui.create_window":
            return "window-1"
        if operation in ("gui.next_event", "gui.wait_event", "web.next_event"):
            return {"type": "click", "id": "save", "value": "ok"}
        return True


class BrokenHostAdapter:
    def invoke(self, operation, payload):
        raise OSError("platform unavailable")


class HostBridgeTests(unittest.TestCase):
    def make_bridge(self, capabilities=("web.content", "web.script", "gui.window")):
        adapter = FakeHostAdapter()
        return HostBridge(adapter, capabilities), adapter

    def execute(self, source, bridge=None, output=None):
        messages = [] if output is None else output
        run_source(source, output=messages.append, host_bridge=bridge)
        return messages

    def test_web_and_native_gui_can_share_one_window(self):
        bridge, adapter = self.make_bridge()
        output = self.execute(
            'import web\n'
            'import gui\n'
            'let page = web.create("Thangix App")\n'
            'web.set_html(page, "<main>Hello</main>")\n'
            'web.set_css(page, "main { color: navy; }")\n'
            'web.set_javascript(page, "document.title = document.title;")\n'
            'let window = gui.create_window("Desktop", 900, 600)\n'
            'gui.label(window, "heading", "Welcome")\n'
            'gui.button(window, "save", "Save")\n'
            'gui.webview(window, "content", page)\n'
            'gui.show(window)\n'
            'let event = gui.next_event(window)\n'
            'print(event["type"])',
            bridge,
        )
        self.assertEqual(output, ["click"])
        operations = [name for name, _ in adapter.calls]
        self.assertEqual(
            operations,
            [
                "web.create", "web.set_html", "web.set_css", "web.set_javascript",
                "gui.create_window", "gui.add_label", "gui.add_button",
                "gui.add_webview", "gui.show", "gui.next_event",
            ],
        )

    def test_web_script_requires_separate_capability(self):
        bridge, _ = self.make_bridge(("web.content",))
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute(
                'import web\nlet page = web.create("App")\nweb.set_javascript(page, "run()")',
                bridge,
            )
        self.assertEqual(caught.exception.code, "E3005")

    def test_html_requires_script_capability_because_it_can_embed_scripts(self):
        bridge, _ = self.make_bridge(("web.content",))
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute(
                'import web\\nlet page = web.create("App")\\nweb.set_html(page, "<script>run()</script>")',
                bridge,
            )
        self.assertEqual(caught.exception.code, "E3005")

    def test_host_adapter_is_required_at_runtime(self):
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import web\nweb.create("App")')
        self.assertEqual(caught.exception.code, "E3005")

    def test_gui_rejects_invalid_window_dimensions(self):
        bridge, _ = self.make_bridge()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import gui\ngui.create_window("App", true, 600)', bridge)
        self.assertEqual(caught.exception.code, "E3004")

    def test_gui_rejects_forged_window_handle(self):
        bridge, _ = self.make_bridge()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import gui\ngui.show("forged-window")', bridge)
        self.assertEqual(caught.exception.code, "E3004")

    def test_web_does_not_expose_arbitrary_navigation(self):
        bridge, _ = self.make_bridge()
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import web\nweb.navigate("https://example.com")', bridge)
        self.assertEqual(caught.exception.code, "E3001")

    def test_adapter_failures_are_normalized(self):
        bridge = HostBridge(BrokenHostAdapter(), ("web.content",))
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import web\nweb.create("App")', bridge)
        self.assertEqual(caught.exception.code, "E3005")

    def test_host_response_rejects_non_language_objects(self):
        class InvalidAdapter:
            def invoke(self, operation, payload):
                return object()

        bridge = HostBridge(InvalidAdapter(), ("web.content",))
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import web\nweb.create("App")', bridge)
        self.assertEqual(caught.exception.code, "E3005")

    def test_host_response_rejects_non_finite_numbers(self):
        class InvalidAdapter:
            def invoke(self, operation, payload):
                return float("inf")

        bridge = HostBridge(InvalidAdapter(), ("web.content",))
        with self.assertRaises(RuntimeErrorThangix) as caught:
            self.execute('import web\nweb.create("App")', bridge)
        self.assertEqual(caught.exception.code, "E3004")

    def test_host_capability_names_are_validated(self):
        with self.assertRaises(ValueError):
            HostBridge(FakeHostAdapter(), ("system.root",))


if __name__ == "__main__":
    unittest.main()
