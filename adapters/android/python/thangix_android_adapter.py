"""JSON adapter between Thangix HostBridge and the Android Kotlin host."""

import json


MAX_REQUEST_CHARS = 1_100_000
MAX_RESPONSE_CHARS = 1_100_000


def _reject_constant(value):
    raise ValueError("Non-finite JSON number is not supported: " + value)


class AndroidJsonHostAdapter:
    """Adapt a Kotlin ThangixAndroidHost instance to HostBridge.invoke()."""

    def __init__(self, android_host):
        invoke_json = getattr(android_host, "invokeJson", None)
        if not callable(invoke_json):
            raise TypeError("android_host must expose invokeJson(operation, payload_json)")
        self._android_host = android_host

    def invoke(self, operation, payload):
        if type(operation) is not str or type(payload) is not dict:
            raise TypeError("operation must be a string and payload must be a dictionary")

        request = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
        if len(request) > MAX_REQUEST_CHARS:
            raise ValueError("Android host request exceeds the size limit")

        response = self._android_host.invokeJson(operation, request)
        if type(response) is not str or len(response) > MAX_RESPONSE_CHARS:
            raise ValueError("Android host returned an invalid or oversized JSON response")

        return json.loads(response, parse_constant=_reject_constant)
