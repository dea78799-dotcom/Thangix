import math


CAPABILITIES = frozenset(("web.content", "web.script", "gui.window"))
_OPERATION_CAPABILITIES = {
    "web.create": ("web.content",),
    "web.set_html": ("web.content", "web.script"),
    "web.set_css": ("web.content",),
    "web.set_javascript": ("web.script",),
    "web.show": ("web.content",),
    "web.close": ("web.content",),
    "web.next_event": ("web.content",),
    "gui.create_window": ("gui.window",),
    "gui.add_label": ("gui.window",),
    "gui.add_button": ("gui.window",),
    "gui.add_text_input": ("gui.window",),
    "gui.add_webview": ("gui.window", "web.content"),
    "gui.set_text": ("gui.window",),
    "gui.set_enabled": ("gui.window",),
    "gui.show": ("gui.window",),
    "gui.close": ("gui.window",),
    "gui.next_event": ("gui.window",),
    "gui.wait_event": ("gui.window",),
}
MAX_HOST_VALUE_DEPTH = 32
MAX_HOST_VALUE_ITEMS = 100_000
MAX_HOST_STRING_LENGTH = 1_000_000


class HostBridgeError(Exception):
    def __init__(self, message, *, code="E3005", hint="Check the host adapter and granted capabilities."):
        super().__init__(str(message))
        self.code = code
        self.hint = hint


def _safe_host_value(value):
    remaining = [MAX_HOST_VALUE_ITEMS]

    def visit(item, depth):
        remaining[0] -= 1
        if remaining[0] < 0 or depth > MAX_HOST_VALUE_DEPTH:
            raise HostBridgeError(
                "Host response exceeds the supported data limits",
                code="E3009",
                hint="Return a smaller, less deeply nested JSON-compatible value.",
            )
        if item is None or type(item) is bool:
            return item
        if type(item) is int:
            if item.bit_length() > 4096:
                raise HostBridgeError("Host response contains an oversized integer", code="E3009")
            return item
        if type(item) is float:
            if not math.isfinite(item):
                raise HostBridgeError("Host response contains a non-finite number", code="E3004")
            return item
        if type(item) is str:
            if len(item) > MAX_HOST_STRING_LENGTH:
                raise HostBridgeError("Host response string exceeds 1000000 character limit", code="E3009")
            return item
        if type(item) is list:
            if len(item) > MAX_HOST_VALUE_ITEMS:
                raise HostBridgeError("Host response array exceeds 100000 item limit", code="E3009")
            return [visit(child, depth + 1) for child in item]
        if type(item) is dict:
            if len(item) > MAX_HOST_VALUE_ITEMS:
                raise HostBridgeError("Host response object exceeds 100000 item limit", code="E3009")
            result = {}
            for key, child in item.items():
                if type(key) is not str or len(key) > 256:
                    raise HostBridgeError("Host response object keys must be strings of at most 256 characters", code="E3004")
                result[key] = visit(child, depth + 1)
            return result
        raise HostBridgeError(
            "Host adapter returned an unsupported value",
            code="E3005",
            hint="Return only null, booleans, finite numbers, strings, arrays, or string-keyed objects.",
        )

    return visit(value, 0)


class HostBridge:
    """Capability-checked bridge from Thangix standard modules to a trusted host adapter."""

    def __init__(self, adapter, capabilities=()):
        if adapter is None or not callable(getattr(adapter, "invoke", None)):
            raise ValueError("adapter must provide an invoke(operation, payload) method")
        try:
            granted = frozenset(capabilities)
        except TypeError:
            raise ValueError("capabilities must be an iterable of capability names") from None
        if any(type(item) is not str or item not in CAPABILITIES for item in granted):
            raise ValueError("unknown host capability")
        self._adapter = adapter
        self._capabilities = granted
        self._handles = {}

    @property
    def capabilities(self):
        return self._capabilities

    def _invoke(self, operation, payload):
        required = _OPERATION_CAPABILITIES.get(operation)
        if required is None:
            raise HostBridgeError("Host operation is not supported", code="E3001")
        missing = [item for item in required if item not in self._capabilities]
        if missing:
            raise HostBridgeError(
                "Host capability is not granted: " + ", ".join(missing),
                code="E3005",
                hint="Grant only the host capabilities required by this application.",
            )
        try:
            result = self._adapter.invoke(operation, dict(payload))
        except HostBridgeError:
            raise
        except Exception:
            raise HostBridgeError(
                "Host adapter operation failed",
                code="E3005",
                hint="Check the host adapter implementation and platform availability.",
            ) from None
        return _safe_host_value(result)

    @staticmethod
    def _validate_handle(value):
        if (
            type(value) is not str
            or not 1 <= len(value) <= 128
            or any(not (ch.isascii() and (ch.isalnum() or ch in "._:-")) for ch in value)
        ):
            raise HostBridgeError(
                "Host adapter returned an invalid handle",
                code="E3005",
                hint="The host adapter must return a short opaque ASCII handle.",
            )
        return value

    def _remember_handle(self, value, kind):
        handle = self._validate_handle(value)
        if handle in self._handles:
            raise HostBridgeError("Host adapter returned a duplicate handle", code="E3005")
        self._handles[handle] = kind
        return handle

    def _require_handle(self, value, kind):
        if type(value) is not str or self._handles.get(value) != kind:
            raise HostBridgeError(
                f"Invalid or unknown {kind} handle",
                code="E3004",
                hint="Use a handle returned by the matching web or GUI creation function.",
            )

    def create_web_app(self, title):
        result = self._invoke("web.create", {"title": title})
        return self._remember_handle(result, "web")

    def web_operation(self, name, app, value=None):
        self._require_handle(app, "web")
        operations = {
            "set_html": ("web.set_html", "html"),
            "set_css": ("web.set_css", "css"),
            "set_javascript": ("web.set_javascript", "javascript"),
            "show": ("web.show", None),
            "close": ("web.close", None),
            "next_event": ("web.next_event", None),
        }
        if name not in operations:
            raise HostBridgeError("Unknown web operation", code="E3001")
        operation, field = operations[name]
        payload = {"app": app}
        if field is not None:
            payload[field] = value
        result = self._invoke(operation, payload)
        if name == "close":
            self._handles.pop(app, None)
        return result

    def create_window(self, title, width, height):
        result = self._invoke(
            "gui.create_window",
            {"title": title, "width": width, "height": height},
        )
        return self._remember_handle(result, "window")

    def gui_operation(self, name, window, *arguments):
        self._require_handle(window, "window")
        operations = {
            "label": ("gui.add_label", ("widget_id", "text")),
            "button": ("gui.add_button", ("widget_id", "label")),
            "text_input": ("gui.add_text_input", ("widget_id", "placeholder")),
            "webview": ("gui.add_webview", ("widget_id", "app")),
            "set_text": ("gui.set_text", ("widget_id", "text")),
            "set_enabled": ("gui.set_enabled", ("widget_id", "enabled")),
            "show": ("gui.show", ()),
            "close": ("gui.close", ()),
            "next_event": ("gui.next_event", ()),
            "wait_event": ("gui.wait_event", ("timeout_ms",)),
        }
        if name not in operations:
            raise HostBridgeError("Unknown GUI operation", code="E3001")
        operation, fields = operations[name]
        if len(arguments) != len(fields):
            raise HostBridgeError("Invalid internal GUI operation arguments", code="E3002")
        payload = {"window": window}
        for field, value in zip(fields, arguments):
            if field == "app":
                self._require_handle(value, "web")
            payload[field] = value
        result = self._invoke(operation, payload)
        if name == "close":
            self._handles.pop(window, None)
        return result
