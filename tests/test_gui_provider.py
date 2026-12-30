import unittest
from abc import ABC

from thangix.gui import GUIEvent, GUIProvider


class FakeGUIProvider(GUIProvider):
    def __init__(self):
        self.operations = []
        self.events = []

    def create_window(self, title, width, height):
        self.operations.append(("create_window", title, width, height))
        return 1

    def add_label(self, window_handle, text):
        self.operations.append(("add_label", window_handle, text))
        return 2

    def add_button(self, window_handle, text, callback_token):
        self.operations.append(("add_button", window_handle, text, callback_token))
        return 3

    def show_window(self, window_handle):
        self.operations.append(("show_window", window_handle))

    def close_window(self, window_handle):
        self.operations.append(("close_window", window_handle))

    def poll_events(self, window_handle):
        self.operations.append(("poll_events", window_handle))
        events, self.events = self.events, []
        return events


class GUIProviderContractTests(unittest.TestCase):
    def test_provider_is_an_abstract_host_boundary(self):
        self.assertTrue(issubclass(GUIProvider, ABC))
        with self.assertRaises(TypeError):
            GUIProvider()

    def test_fake_provider_records_window_and_widget_operations(self):
        provider = FakeGUIProvider()

        window = provider.create_window("Thangix", 480, 360)
        label = provider.add_label(window, "Welcome")
        button = provider.add_button(window, "Close", callback_token=7)
        provider.show_window(window)
        provider.close_window(window)

        self.assertEqual((window, label, button), (1, 2, 3))
        self.assertEqual(
            provider.operations,
            [
                ("create_window", "Thangix", 480, 360),
                ("add_label", 1, "Welcome"),
                ("add_button", 1, "Close", 7),
                ("show_window", 1),
                ("close_window", 1),
            ],
        )

    def test_poll_events_returns_and_drains_queued_events(self):
        provider = FakeGUIProvider()
        event = GUIEvent(kind="click", widget_handle=3, callback_token=7)
        provider.events.append(event)

        self.assertEqual(provider.poll_events(1), [event])
        self.assertEqual(provider.poll_events(1), [])

    def test_gui_event_rejects_unknown_event_kinds(self):
        with self.assertRaises(ValueError):
            GUIEvent(kind="launch-command", widget_handle=3, callback_token=7)


if __name__ == "__main__":
    unittest.main()
