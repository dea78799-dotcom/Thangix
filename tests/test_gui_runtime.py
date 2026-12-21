import threading
import unittest

from thangix.gui import GUIEvent, GUIProvider
from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.runtime import Interpreter, RuntimeErrorThangix


class FakeGUIProvider(GUIProvider):
    def __init__(self):
        self.operations = []
        self.events = []
        self.button_handles = {}
        self.poll_count = 0

    def create_window(self, title, width, height):
        self.operations.append(("create_window", title, width, height))
        return 11

    def add_label(self, window_handle, text):
        self.operations.append(("add_label", window_handle, text))
        return 12

    def add_button(self, window_handle, text, callback_token):
        self.operations.append(("add_button", window_handle, text, callback_token))
        self.button_handles[callback_token] = 13
        self.events.append(
            GUIEvent(kind="click", widget_handle=13, callback_token=callback_token)
        )
        return 13

    def show_window(self, window_handle):
        self.operations.append(("show_window", window_handle))

    def close_window(self, window_handle):
        self.operations.append(("close_window", window_handle))

    def poll_events(self, window_handle):
        self.operations.append(("poll_events", window_handle))
        self.poll_count += 1
        events, self.events = self.events, []
        return events


class GUIRuntimeIntegrationTests(unittest.TestCase):
    def execute(self, source, provider=None):
        output = []
        program = Parser(Lexer(source).tokenize()).parse()
        interpreter = Interpreter(output=output.append, gui_provider=provider)
        interpreter.run(program)
        return output, interpreter

    def test_gui_calls_use_injected_provider_and_dispatch_callback_on_interpreter_thread(self):
        provider = FakeGUIProvider()
        caller_thread = threading.get_ident()
        callback_threads = []

        class ThreadRecordingInterpreter(Interpreter):
            def output_callback(self, value):
                callback_threads.append(threading.get_ident())

        output = []
        source = (
            "import gui\n"
            "fn clicked() { print(\"clicked\") }\n"
            "let window = gui.window(\"Test\", 320, 240)\n"
            "gui.label(window, \"Hello\")\n"
            "gui.button(window, \"Click\", clicked)\n"
            "gui.show(window)\n"
            "gui.run(window)"
        )
        program = Parser(Lexer(source).tokenize()).parse()
        interpreter = Interpreter(output=output.append, gui_provider=provider)
        interpreter.run(program)

        self.assertEqual(output, ["clicked"])
        self.assertEqual(
            [operation[0] for operation in provider.operations],
            ["create_window", "add_label", "add_button", "show_window", "poll_events", "poll_events"],
        )
        self.assertEqual(callback_threads, [])
        self.assertEqual(provider.operations[0], ("create_window", "Test", 320, 240))
        self.assertEqual(provider.operations[1], ("add_label", 11, "Hello"))
        self.assertEqual(provider.operations[2][:3], ("add_button", 11, "Click"))
        self.assertEqual(provider.operations[3], ("show_window", 11))
        self.assertEqual(caller_thread, threading.get_ident())

    def test_gui_operation_without_provider_fails_with_stable_diagnostic(self):
        source = 'import gui\nlet window = gui.window("Test", 320, 240)'
        with self.assertRaisesRegex(RuntimeErrorThangix, "GUI provider is not configured") as caught:
            self.execute(source)
        self.assertEqual(caught.exception.code, "E3016")

    def test_invalid_window_dimensions_are_rejected_before_provider_call(self):
        provider = FakeGUIProvider()
        source = 'import gui\nlet window = gui.window("Test", 99, 240)'
        with self.assertRaisesRegex(RuntimeErrorThangix, "width and height") as caught:
            self.execute(source, provider)
        self.assertEqual(caught.exception.code, "E3018")
        self.assertEqual(provider.operations, [])

    def test_closed_window_handle_cannot_be_reused(self):
        provider = FakeGUIProvider()
        source = (
            'import gui\n'
            'let window = gui.window("Test", 320, 240)\n'
            'gui.close(window)\n'
            'gui.show(window)'
        )
        with self.assertRaisesRegex(RuntimeErrorThangix, "invalid or closed GUI handle") as caught:
            self.execute(source, provider)
        self.assertEqual(caught.exception.code, "E3017")
        self.assertEqual(
            provider.operations,
            [("create_window", "Test", 320, 240), ("close_window", 11)],
        )


if __name__ == "__main__":
    unittest.main()
