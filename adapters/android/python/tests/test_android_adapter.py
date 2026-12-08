import json
import unittest

from thangix_android_adapter import AndroidJsonHostAdapter


class FakeAndroidHost:
    def __init__(self, response='true'):
        self.response = response
        self.calls = []

    def invokeJson(self, operation, payload_json):
        self.calls.append((operation, json.loads(payload_json)))
        return self.response


class AndroidJsonHostAdapterTests(unittest.TestCase):
    def test_converts_hostbridge_call_to_json_protocol(self):
        host = FakeAndroidHost('{"type":"click","id":"save"}')
        adapter = AndroidJsonHostAdapter(host)

        result = adapter.invoke("gui.next_event", {"window": "window-1"})

        self.assertEqual(result, {"type": "click", "id": "save"})
        self.assertEqual(host.calls, [("gui.next_event", {"window": "window-1"})])

    def test_preserves_unicode_and_boolean_values(self):
        host = FakeAndroidHost("true")
        adapter = AndroidJsonHostAdapter(host)

        self.assertIs(adapter.invoke("gui.set_enabled", {
            "window": "window-1",
            "widget_id": "save",
            "enabled": False,
            "text": "Xin chào",
        }), True)
        self.assertEqual(host.calls[0][1]["text"], "Xin chào")
        self.assertIs(host.calls[0][1]["enabled"], False)

    def test_rejects_non_json_payload_values(self):
        adapter = AndroidJsonHostAdapter(FakeAndroidHost())
        with self.assertRaises(ValueError):
            adapter.invoke("gui.show", {"window": float("inf")})

    def test_rejects_invalid_host_json(self):
        adapter = AndroidJsonHostAdapter(FakeAndroidHost("not-json"))
        with self.assertRaises(json.JSONDecodeError):
            adapter.invoke("gui.next_event", {"window": "window-1"})

    def test_rejects_non_finite_host_json(self):
        adapter = AndroidJsonHostAdapter(FakeAndroidHost("NaN"))
        with self.assertRaises(ValueError):
            adapter.invoke("gui.next_event", {"window": "window-1"})

    def test_requires_kotlin_host_method(self):
        with self.assertRaises(TypeError):
            AndroidJsonHostAdapter(object())


if __name__ == "__main__":
    unittest.main()
