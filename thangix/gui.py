from abc import ABC, abstractmethod
from dataclasses import dataclass


MAX_WINDOWS = 8
MAX_WIDGETS_PER_WINDOW = 128
MAX_WINDOW_TITLE_LENGTH = 128
MAX_WIDGET_TEXT_LENGTH = 4096
MAX_DIMENSION = 4096
MAX_EVENTS_PER_POLL = 256


class GUIProviderUnavailable(Exception):
    """Raised when the host cannot initialize a desktop GUI toolkit."""


class GUIError(Exception):
    def __init__(self, message, *, code, hint):
        super().__init__(message)
        self.code = code
        self.hint = hint


@dataclass(frozen=True)
class GUIEvent:
    kind: str
    widget_handle: int
    callback_token: int

    def __post_init__(self):
        if self.kind != "click":
            raise ValueError("Unsupported GUI event kind")
        for name, value in (
            ("widget_handle", self.widget_handle),
            ("callback_token", self.callback_token),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True)
class GUIHandle:
    owner: object
    kind: str
    native_handle: int


class GUIProvider(ABC):
    """Toolkit-independent host boundary for GUI operations."""

    @abstractmethod
    def create_window(self, title, width, height):
        raise NotImplementedError

    @abstractmethod
    def add_label(self, window_handle, text):
        raise NotImplementedError

    @abstractmethod
    def add_button(self, window_handle, text, callback_token):
        raise NotImplementedError

    @abstractmethod
    def show_window(self, window_handle):
        raise NotImplementedError

    @abstractmethod
    def close_window(self, window_handle):
        raise NotImplementedError

    @abstractmethod
    def poll_events(self, window_handle):
        """Block until events are available or the window closes.

        Return a non-empty sequence of GUIEvent objects when events arrive.
        Return an empty sequence only after the window has closed.
        """
        raise NotImplementedError


class GUIHostModule:
    """Interpreter-scoped GUI facade; platform toolkits stay in the host."""

    def __init__(self, provider):
        self.provider = provider
        self._owner = object()
        self._windows = {}

    def call(self, name, arguments, interpreter):
        if self.provider is None:
            raise GUIError(
                "GUI provider is not configured",
                code="E3016",
                hint="Run this program from a host that supplies a GUI provider.",
            )
        methods = {
            "window": self._window,
            "label": self._label,
            "button": self._button,
            "show": self._show,
            "close": self._close,
            "run": self._run,
        }
        method = methods.get(name)
        if method is None:
            raise GUIError(
                f"Unknown gui function '{name}'",
                code="E3018",
                hint="Use gui.window(), gui.label(), gui.button(), gui.show(), gui.close(), or gui.run().",
            )
        return method(arguments, interpreter)

    @staticmethod
    def _arity(name, arguments, expected):
        if len(arguments) != expected:
            raise GUIError(
                f"gui.{name}() expects {expected} argument(s), got {len(arguments)}",
                code="E3018",
                hint=f"Pass exactly {expected} argument(s) to gui.{name}().",
            )

    @staticmethod
    def _text(name, value, maximum):
        if type(value) is not str or len(value) > maximum:
            raise GUIError(
                f"gui.{name}() text must be a string of at most {maximum} characters",
                code="E3018",
                hint=f"Pass a string containing no more than {maximum} characters.",
            )

    @staticmethod
    def _positive_native_handle(value):
        return isinstance(value, int) and not isinstance(value, bool) and value > 0

    def _provider_call(self, method, *arguments):
        try:
            result = method(*arguments)
        except GUIProviderUnavailable:
            raise GUIError(
                "Desktop GUI is unavailable on this host",
                code="E3016",
                hint="Use a Python build with Tk support and run inside a graphical desktop session.",
            ) from None
        except Exception:
            raise GUIError(
                "GUI provider operation failed",
                code="E3019",
                hint="Check the host GUI adapter and its window lifecycle.",
            ) from None
        return result

    def _window_state(self, handle):
        if (
            not isinstance(handle, GUIHandle)
            or handle.kind != "window"
            or handle.owner is not self._owner
            or handle not in self._windows
        ):
            raise GUIError(
                "invalid or closed GUI handle",
                code="E3017",
                hint="Use an open window handle created by this interpreter.",
            )
        return self._windows[handle]

    def _window(self, arguments, interpreter):
        self._arity("window", arguments, 3)
        title, width, height = arguments
        self._text("window", title, MAX_WINDOW_TITLE_LENGTH)
        if (
            type(width) is not int
            or type(height) is not int
            or not 100 <= width <= MAX_DIMENSION
            or not 100 <= height <= MAX_DIMENSION
        ):
            raise GUIError(
                "gui.window() width and height must be integers from 100 to 4096",
                code="E3018",
                hint="Choose integer width and height values between 100 and 4096.",
            )
        if len(self._windows) >= MAX_WINDOWS:
            raise GUIError(
                f"GUI window limit exceeded ({MAX_WINDOWS})",
                code="E3018",
                hint=f"Close a window before creating more than {MAX_WINDOWS} windows.",
            )
        native = self._provider_call(self.provider.create_window, title, width, height)
        if not self._positive_native_handle(native):
            raise GUIError(
                "GUI provider returned an invalid window handle",
                code="E3019",
                hint="The host GUI adapter must return a positive integer handle.",
            )
        if any(existing.native_handle == native for existing in self._windows):
            raise GUIError(
                "GUI provider returned an invalid window handle",
                code="E3019",
                hint="The host GUI adapter must return a unique handle for each open window.",
            )
        handle = GUIHandle(self._owner, "window", native)
        self._windows[handle] = {
            "widgets": 0,
            "callbacks": {},
            "next_callback": 1,
            "shown": False,
        }
        return handle

    def _label(self, arguments, interpreter):
        self._arity("label", arguments, 2)
        window, text = arguments
        state = self._window_state(window)
        self._text("label", text, MAX_WIDGET_TEXT_LENGTH)
        if state["widgets"] >= MAX_WIDGETS_PER_WINDOW:
            raise GUIError(
                f"GUI widget limit exceeded ({MAX_WIDGETS_PER_WINDOW})",
                code="E3018",
                hint=f"Keep each window at or below {MAX_WIDGETS_PER_WINDOW} widgets.",
            )
        native = self._provider_call(self.provider.add_label, window.native_handle, text)
        if not self._positive_native_handle(native):
            raise GUIError(
                "GUI provider returned an invalid widget handle",
                code="E3019",
                hint="The host GUI adapter must return a positive integer handle.",
            )
        state["widgets"] += 1
        return GUIHandle(self._owner, "label", native)

    def _button(self, arguments, interpreter):
        self._arity("button", arguments, 3)
        window, text, handler = arguments
        state = self._window_state(window)
        self._text("button", text, MAX_WIDGET_TEXT_LENGTH)
        if state["widgets"] >= MAX_WIDGETS_PER_WINDOW:
            raise GUIError(
                f"GUI widget limit exceeded ({MAX_WIDGETS_PER_WINDOW})",
                code="E3018",
                hint=f"Keep each window at or below {MAX_WIDGETS_PER_WINDOW} widgets.",
            )
        call = getattr(handler, "call", None)
        declaration = getattr(handler, "declaration", None)
        parameters = getattr(declaration, "parameters", None)
        if not callable(call) or parameters != []:
            raise GUIError(
                "gui.button() handler must be a declared zero-argument function",
                code="E3020",
                hint="Declare fn handler() { ... } and pass handler to gui.button().",
            )
        token = state["next_callback"]
        native = self._provider_call(
            self.provider.add_button,
            window.native_handle,
            text,
            token,
        )
        if not self._positive_native_handle(native):
            raise GUIError(
                "GUI provider returned an invalid widget handle",
                code="E3019",
                hint="The host GUI adapter must return a positive integer handle.",
            )
        state["next_callback"] += 1
        state["widgets"] += 1
        state["callbacks"][token] = (native, handler)
        return GUIHandle(self._owner, "button", native)

    def _show(self, arguments, interpreter):
        self._arity("show", arguments, 1)
        window = arguments[0]
        state = self._window_state(window)
        self._provider_call(self.provider.show_window, window.native_handle)
        state["shown"] = True
        return None

    def _close(self, arguments, interpreter):
        self._arity("close", arguments, 1)
        window = arguments[0]
        self._window_state(window)
        self._provider_call(self.provider.close_window, window.native_handle)
        del self._windows[window]
        return None

    def _run(self, arguments, interpreter):
        self._arity("run", arguments, 1)
        window = arguments[0]
        state = self._window_state(window)
        if not state["shown"]:
            raise GUIError(
                "gui.run() requires a visible window",
                code="E3018",
                hint="Call gui.show(window) before gui.run(window).",
            )
        try:
            while window in self._windows:
                events = self._provider_call(
                    self.provider.poll_events,
                    window.native_handle,
                )
                if not isinstance(events, (list, tuple)) or len(events) > MAX_EVENTS_PER_POLL:
                    raise GUIError(
                        "GUI provider returned an invalid event batch",
                        code="E3019",
                        hint=f"Return a sequence of at most {MAX_EVENTS_PER_POLL} GUI events.",
                    )
                if not events:
                    del self._windows[window]
                    return None
                for event in events:
                    interpreter.tick()
                    if not isinstance(event, GUIEvent):
                        raise GUIError(
                            "GUI provider returned an invalid event",
                            code="E3019",
                            hint="Return GUIEvent instances from poll_events().",
                        )
                    callback = state["callbacks"].get(event.callback_token)
                    if callback is None or callback[0] != event.widget_handle:
                        raise GUIError(
                            "GUI event does not match a registered callback",
                            code="E3020",
                            hint="Only emit click events for registered buttons.",
                        )
                    callback[1].call(interpreter, [])
                    if window not in self._windows:
                        return None
        except Exception:
            if window in self._windows:
                try:
                    self.provider.close_window(window.native_handle)
                except Exception:
                    pass
                del self._windows[window]
            raise
        return None

    def close_all(self):
        """Best-effort cleanup for windows left open when a program exits."""
        for handle in list(self._windows):
            try:
                self.provider.close_window(handle.native_handle)
            except Exception:
                pass
            self._windows.pop(handle, None)
