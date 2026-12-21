import threading
import unittest
from unittest.mock import patch

from thangix.gui import GUIEvent, GUIProviderUnavailable
from thangix.gui_tk import TkinterGUIProvider


class FakeVariable:
    def __init__(self, master=None, value=False):
        self.value = value

    def set(self, value):
        self.value = value

    def get(self):
        return self.value


class FakeWidget:
    def __init__(self, master, **kwargs):
        self.master = master
        self.kwargs = kwargs
        self.packed = False
        master.widgets.append(self)

    def pack(self, **kwargs):
        self.packed = True


class FakeButton(FakeWidget):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.command = kwargs["command"]

    def invoke(self):
        self.command()


class FakeWindow:
    def __init__(self, master=None):
        self.master = master
        self.title_text = None
        self.geometry_text = None
        self.withdrawn = False
        self.visible = False
        self.destroyed = False
        self.protocol_callback = None
        self.widgets = []
        self.wait_action = None

    def title(self, value):
        self.title_text = value

    def geometry(self, value):
        self.geometry_text = value

    def withdraw(self):
        self.withdrawn = True

    def deiconify(self):
        self.visible = True

    def protocol(self, name, callback):
        self.protocol_callback = callback

    def destroy(self):
        self.destroyed = True

    def wait_variable(self, variable):
        if self.wait_action is None:
            raise AssertionError("test did not provide a GUI event")
        action, self.wait_action = self.wait_action, None
        action()
        if not variable.get():
            raise AssertionError("GUI event did not wake the provider")


class FakeTk:
    Tk = FakeWindow
    Toplevel = FakeWindow
    BooleanVar = FakeVariable
    Label = FakeWidget
    Button = FakeButton


class TkinterGUIProviderTests(unittest.TestCase):
    def setUp(self):
        self.provider = TkinterGUIProvider(tk_module=FakeTk)

    def test_creates_hidden_root_and_configures_desktop_window(self):
        handle = self.provider.create_window("Thangix", 480, 360)
        state = self.provider._windows[handle]

        self.assertEqual(state["window"].title_text, "Thangix")
        self.assertEqual(state["window"].geometry_text, "480x360")
        self.assertTrue(state["window"].withdrawn)
        self.assertTrue(state["root"].withdrawn)

        self.provider.show_window(handle)
        self.assertTrue(state["window"].visible)

    def test_button_click_is_returned_as_a_gui_event(self):
        handle = self.provider.create_window("Test", 320, 240)
        button_handle = self.provider.add_button(handle, "Click", 7)
        state = self.provider._windows[handle]

        state["window"].wait_action = state["window"].widgets[0].invoke
        events = self.provider.poll_events(handle)

        self.assertEqual(button_handle, 1)
        self.assertEqual(
            events,
            [GUIEvent(kind="click", widget_handle=button_handle, callback_token=7)],
        )

    def test_window_manager_close_ends_event_polling_and_destroys_window(self):
        handle = self.provider.create_window("Test", 320, 240)
        state = self.provider._windows[handle]
        state["window"].wait_action = state["window"].protocol_callback

        self.assertEqual(self.provider.poll_events(handle), [])
        self.assertTrue(state["window"].destroyed)
        self.assertNotIn(handle, self.provider._windows)

    def test_pending_event_queue_is_bounded(self):
        handle = self.provider.create_window("Test", 320, 240)
        self.provider.add_button(handle, "Click", 1)
        button = self.provider._windows[handle]["window"].widgets[0]

        for _ in range(257):
            button.invoke()

        with self.assertRaisesRegex(RuntimeError, "event queue limit"):
            self.provider.poll_events(handle)

    def test_closing_one_window_does_not_close_another(self):
        first = self.provider.create_window("First", 320, 240)
        second = self.provider.create_window("Second", 320, 240)
        first_window = self.provider._windows[first]["window"]
        second_window = self.provider._windows[second]["window"]

        self.provider.close_window(first)

        self.assertTrue(first_window.destroyed)
        self.assertFalse(second_window.destroyed)
        self.assertIn(second, self.provider._windows)

    def test_tkinter_is_not_imported_until_a_window_is_created(self):
        provider = TkinterGUIProvider()
        self.assertIsNone(provider._tk)

    def test_toolkit_operations_are_confined_to_the_creating_thread(self):
        handle = self.provider.create_window("Test", 320, 240)
        errors = []

        def use_provider_from_another_thread():
            try:
                self.provider.show_window(handle)
            except RuntimeError as error:
                errors.append(str(error))

        worker = threading.Thread(target=use_provider_from_another_thread)
        worker.start()
        worker.join()

        self.assertEqual(
            errors,
            ["Tkinter GUI operations must stay on the creating thread"],
        )

    def test_missing_tkinter_is_reported_as_provider_unavailable(self):
        provider = TkinterGUIProvider()
        real_import = __import__

        def import_without_tkinter(name, *args, **kwargs):
            if name == "tkinter":
                raise ImportError("Tkinter is unavailable")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=import_without_tkinter):
            with self.assertRaises(GUIProviderUnavailable):
                provider.create_window("Test", 320, 240)


if __name__ == "__main__":
    unittest.main()
