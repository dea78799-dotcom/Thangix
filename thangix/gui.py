from abc import ABC, abstractmethod
from dataclasses import dataclass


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
        raise NotImplementedError
