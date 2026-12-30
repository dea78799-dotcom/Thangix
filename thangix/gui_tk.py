import threading

from .gui import (
    GUIEvent,
    GUIProvider,
    GUIProviderUnavailable,
    MAX_EVENTS_PER_POLL,
)


class TkinterGUIProvider(GUIProvider):
    """Optional desktop provider using Python's standard Tkinter toolkit."""

    def __init__(self, tk_module=None):
        self._tk = tk_module
        self._root = None
        self._windows = {}
        self._next_window = 1
        self._next_widget = 1
        self._thread_id = None

    def _assert_thread(self):
        current = threading.get_ident()
        if self._thread_id is None:
            self._thread_id = current
        elif self._thread_id != current:
            raise RuntimeError("Tkinter GUI operations must stay on the creating thread")

    def _toolkit(self):
        if self._tk is None:
            try:
                import tkinter
            except ImportError:
                raise GUIProviderUnavailable() from None
            self._tk = tkinter
        return self._tk

    def _ensure_root(self, toolkit):
        if self._root is None:
            root = None
            try:
                root = toolkit.Tk()
                root.withdraw()
            except Exception:
                if root is not None:
                    try:
                        root.destroy()
                    except Exception:
                        pass
                raise GUIProviderUnavailable() from None
            self._root = root
        return self._root

    def _state(self, handle):
        if isinstance(handle, bool) or not isinstance(handle, int):
            raise ValueError("invalid GUI window handle")
        state = self._windows.get(handle)
        if state is None:
            raise ValueError("unknown or closed GUI window")
        return state

    def create_window(self, title, width, height):
        self._assert_thread()
        toolkit = self._toolkit()
        root = self._ensure_root(toolkit)
        window = None
        try:
            window = toolkit.Toplevel(root)
            window.title(title)
            window.geometry(f"{width}x{height}")
            window.withdraw()
            wake = toolkit.BooleanVar(master=window, value=False)
        except Exception:
            if window is not None:
                try:
                    window.destroy()
                except Exception:
                    pass
            if not self._windows:
                try:
                    root.destroy()
                finally:
                    self._root = None
            raise
        handle = self._next_window
        self._next_window += 1
        self._windows[handle] = {
            "window": window,
            "root": root,
            "wake": wake,
            "events": [],
            "overflow": False,
            "closed": False,
            "widgets": [],
        }
        try:
            window.protocol(
                "WM_DELETE_WINDOW",
                lambda window_handle=handle: self._request_close(window_handle),
            )
        except Exception:
            self._destroy_window(handle)
            raise
        return handle

    def add_label(self, window_handle, text):
        self._assert_thread()
        state = self._state(window_handle)
        widget_handle = self._next_widget
        self._next_widget += 1
        widget = self._toolkit().Label(state["window"], text=text)
        widget.pack(anchor="w", padx=8, pady=4)
        state["widgets"].append(widget)
        return widget_handle

    def add_button(self, window_handle, text, callback_token):
        self._assert_thread()
        state = self._state(window_handle)
        widget_handle = self._next_widget
        self._next_widget += 1
        widget = self._toolkit().Button(
            state["window"],
            text=text,
            command=lambda: self._enqueue_click(
                window_handle,
                widget_handle,
                callback_token,
            ),
        )
        widget.pack(anchor="w", padx=8, pady=4)
        state["widgets"].append(widget)
        return widget_handle

    def _enqueue_click(self, window_handle, widget_handle, callback_token):
        state = self._windows.get(window_handle)
        if state is None or state["closed"]:
            return
        if len(state["events"]) >= MAX_EVENTS_PER_POLL:
            state["overflow"] = True
        else:
            state["events"].append(
                GUIEvent(
                    kind="click",
                    widget_handle=widget_handle,
                    callback_token=callback_token,
                )
            )
        state["wake"].set(True)

    def show_window(self, window_handle):
        self._assert_thread()
        state = self._state(window_handle)
        state["window"].deiconify()

    def _request_close(self, window_handle):
        state = self._windows.get(window_handle)
        if state is None or state["closed"]:
            return
        state["closed"] = True
        state["wake"].set(True)

    def _destroy_window(self, window_handle):
        state = self._windows.pop(window_handle, None)
        if state is None:
            return
        try:
            state["window"].destroy()
        finally:
            if not self._windows:
                root, self._root = self._root, None
                if root is not None:
                    root.destroy()

    def close_window(self, window_handle):
        self._assert_thread()
        self._state(window_handle)
        self._destroy_window(window_handle)

    def poll_events(self, window_handle):
        self._assert_thread()
        state = self._state(window_handle)
        if state["overflow"]:
            self._destroy_window(window_handle)
            raise RuntimeError("GUI event queue limit exceeded")
        if not state["events"] and not state["closed"]:
            state["wake"].set(False)
            state["window"].wait_variable(state["wake"])
        if state["overflow"]:
            self._destroy_window(window_handle)
            raise RuntimeError("GUI event queue limit exceeded")
        if state["closed"]:
            self._destroy_window(window_handle)
            return []
        events = state["events"]
        state["events"] = []
        state["wake"].set(False)
        return events
