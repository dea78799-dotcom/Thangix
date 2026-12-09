"""Host-mediated System API contract primitives.

This module is an embedding-host interface only. It is not exposed to Thangix
source code and does not perform operating-system operations.
"""
from dataclasses import dataclass
import json
import re
import threading
from typing import Protocol


MAX_SYSTEM_VALUE_BYTES = 1_048_576
MAX_SYSTEM_CALLS = 100_000
MAX_SYSTEM_CONCURRENT_CALLS = 16
_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_.-]{0,127}$")
_FIELD = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_ALLOWED_FIELD_TYPES = (str, int, float, bool, list, dict, type(None))


class SystemAPIError(Exception):
    """Normalized, non-sensitive System API failure."""

    def __init__(self, message, *, code="E4004", hint="Check the host operation and its granted capability."):
        super().__init__(str(message))
        self.code = code
        self.hint = hint


@dataclass(frozen=True)
class OperationDescriptor:
    """Immutable host registration for one fixed operation."""

    name: str
    version: int
    capability: str
    request_fields: tuple
    response_types: tuple
    max_request_bytes: int = MAX_SYSTEM_VALUE_BYTES
    max_response_bytes: int = MAX_SYSTEM_VALUE_BYTES

    def __post_init__(self):
        if type(self.name) is not str or not _IDENTIFIER.fullmatch(self.name):
            raise ValueError("operation name must be a valid lowercase identifier")
        if type(self.version) is not int or self.version < 1:
            raise ValueError("operation version must be a positive integer")
        if type(self.capability) is not str or not _IDENTIFIER.fullmatch(self.capability):
            raise ValueError("capability must be a valid identifier")
        if type(self.request_fields) is not tuple:
            raise ValueError("request_fields must be a tuple of (name, type) pairs")
        seen = set()
        for item in self.request_fields:
            if type(item) is not tuple or len(item) != 2:
                raise ValueError("each request field must be a (name, type) pair")
            name, expected = item
            if type(name) is not str or not _FIELD.fullmatch(name) or name in seen:
                raise ValueError("request field names must be unique valid identifiers")
            if expected not in _ALLOWED_FIELD_TYPES:
                raise ValueError("request field type is not supported")
            seen.add(name)
        if type(self.response_types) is not tuple or not self.response_types:
            raise ValueError("response_types must be a non-empty tuple")
        if any(item not in _ALLOWED_FIELD_TYPES for item in self.response_types):
            raise ValueError("response type is not supported")
        for value, label in (
            (self.max_request_bytes, "max_request_bytes"),
            (self.max_response_bytes, "max_response_bytes"),
        ):
            if type(value) is not int or not 1 <= value <= MAX_SYSTEM_VALUE_BYTES:
                raise ValueError(f"{label} must be between 1 byte and 1 MiB")


class CapabilityManager:
    """Thread-safe, deny-by-default capability grants owned by the embedding host."""

    def __init__(self, grants=()):
        if type(grants) is str:
            raise ValueError("capability grants must be an iterable of identifiers")
        try:
            values = tuple(grants)
        except TypeError:
            raise ValueError("capability grants must be an iterable of identifiers") from None
        if any(type(value) is not str or not _IDENTIFIER.fullmatch(value) for value in values):
            raise ValueError("invalid capability grant")
        self._grants = frozenset(values)
        self._lock = threading.RLock()

    def allows(self, capability):
        if type(capability) is not str or not _IDENTIFIER.fullmatch(capability):
            return False
        with self._lock:
            return capability in self._grants

    def require(self, capability):
        if not self.allows(capability):
            raise SystemAPIError(
                "Required system capability is not granted",
                code="E4003",
                hint="Ask the trusted embedding host to grant only the required capability.",
            )

    def grant(self, capability):
        if type(capability) is not str or not _IDENTIFIER.fullmatch(capability):
            raise ValueError("invalid capability grant")
        with self._lock:
            self._grants = self._grants | {capability}

    def revoke(self, capability):
        if type(capability) is not str or not _IDENTIFIER.fullmatch(capability):
            raise ValueError("invalid capability identifier")
        with self._lock:
            self._grants = self._grants - {capability}

    @property
    def grants(self):
        with self._lock:
            return self._grants


class HostAdapter(Protocol):
    """Trusted host contract. Implementations own all platform-specific resources."""

    def execute(self, operation, request):
        """Execute one registered operation and return a JSON-compatible value."""
        ...


def _validate_json_tree(value, *, depth=0, seen=None, budget=None):
    if seen is None:
        seen = set()
    if budget is None:
        budget = [0]
    if depth > 100:
        raise ValueError("JSON nesting limit exceeded")
    budget[0] += 1
    if budget[0] > 100_000:
        raise ValueError("JSON item limit exceeded")
    value_type = type(value)
    if value is None or value_type in (str, bool):
        if value_type is str:
            value.encode("utf-8")
        return
    if value_type is int:
        if value.bit_length() > 4096:
            raise ValueError("JSON integer limit exceeded")
        return
    if value_type is float:
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("JSON numbers must be finite")
        return
    if value_type not in (list, dict):
        raise ValueError("unsupported JSON value type")
    identity = id(value)
    if identity in seen:
        raise ValueError("cyclic JSON value")
    seen.add(identity)
    try:
        if value_type is list:
            for item in value:
                _validate_json_tree(item, depth=depth + 1, seen=seen, budget=budget)
        else:
            for key, item in value.items():
                if type(key) is not str:
                    raise ValueError("JSON object keys must be strings")
                key.encode("utf-8")
                _validate_json_tree(item, depth=depth + 1, seen=seen, budget=budget)
    finally:
        seen.remove(identity)


def _encode_bounded(value, limit, label):
    try:
        _validate_json_tree(value)
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError, RecursionError):
        raise SystemAPIError(
            f"{label} is not a supported JSON-compatible value",
            code="E4002",
            hint="Use bounded strings, finite numbers, booleans, null, arrays, and string-keyed objects.",
        ) from None
    if len(encoded) > limit:
        raise SystemAPIError(
            f"{label} exceeds its configured size limit",
            code="E4006",
            hint="Reduce the value to fit the operation's configured byte limit.",
        )
    try:
        return encoded, json.loads(encoded)
    except (ValueError, RecursionError):
        raise SystemAPIError(f"{label} could not be copied safely", code="E4002") from None


class SystemAPI:
    """Validates fixed host registrations and mediates bounded adapter calls.

    The adapter and operation registry are supplied by trusted host code. This
    class is not registered as a Thangix standard module in this phase.
    """

    def __init__(self, adapter, operations, capabilities=None, *, max_calls=MAX_SYSTEM_CALLS,
                 max_concurrent_calls=MAX_SYSTEM_CONCURRENT_CALLS):
        if adapter is None or not callable(getattr(adapter, "execute", None)):
            raise ValueError("adapter must implement execute(operation, request)")
        if type(operations) not in (tuple, list) or not operations:
            raise ValueError("operations must be a non-empty tuple or list of descriptors")
        if type(max_calls) is not int or not 1 <= max_calls <= MAX_SYSTEM_CALLS:
            raise ValueError("max_calls must be between 1 and 100000")
        if type(max_concurrent_calls) is not int or not 1 <= max_concurrent_calls <= MAX_SYSTEM_CONCURRENT_CALLS:
            raise ValueError("max_concurrent_calls must be between 1 and 16")
        registry = {}
        for descriptor in operations:
            if type(descriptor) is not OperationDescriptor:
                raise ValueError("operations must contain OperationDescriptor values")
            if descriptor.name in registry:
                raise ValueError("duplicate system operation registration")
            registry[descriptor.name] = descriptor
        self._adapter = adapter
        self._operations = registry
        self._capabilities = capabilities if capabilities is not None else CapabilityManager()
        if type(self._capabilities) is not CapabilityManager:
            raise ValueError("capabilities must be a trusted CapabilityManager")
        self._max_calls = max_calls
        self._max_concurrent_calls = max_concurrent_calls
        self._calls = 0
        self._active = 0
        self._closed = False
        self._condition = threading.Condition()

    @property
    def closed(self):
        with self._condition:
            return self._closed

    def invoke(self, operation, request):
        if type(operation) is not str:
            raise SystemAPIError("System operation name must be a string", code="E4002")
        descriptor = self._operations.get(operation)
        if descriptor is None:
            raise SystemAPIError("System operation is not registered", code="E4001")
        self._capabilities.require(descriptor.capability)
        if type(request) is not dict:
            raise SystemAPIError("System operation request must be an object", code="E4002")
        expected = dict(descriptor.request_fields)
        if set(request) != set(expected):
            raise SystemAPIError("System operation request fields do not match its schema", code="E4002")
        for name, expected_type in expected.items():
            if type(request[name]) is not expected_type:
                raise SystemAPIError(f"System operation field '{name}' has an invalid type", code="E4002")
        _, safe_request = _encode_bounded(request, descriptor.max_request_bytes, "System request")

        with self._condition:
            if self._closed:
                raise SystemAPIError("System API is closed", code="E4004")
            if self._calls >= self._max_calls:
                raise SystemAPIError("System API call limit exceeded", code="E4006")
            if self._active >= self._max_concurrent_calls:
                raise SystemAPIError("System API concurrency limit exceeded", code="E4006")
            self._calls += 1
            self._active += 1
        try:
            try:
                result = self._adapter.execute(operation, safe_request)
            except NotImplementedError:
                raise SystemAPIError(
                    "System operation is unsupported by this host adapter",
                    code="E4007",
                    hint="Use a host adapter that explicitly supports this registered operation.",
                ) from None
            except Exception:
                raise SystemAPIError(
                    "Trusted host adapter operation failed",
                    code="E4004",
                    hint="Check the trusted host adapter implementation and host environment.",
                ) from None
            if type(result) not in descriptor.response_types:
                raise SystemAPIError("System operation returned an invalid result type", code="E4002")
            _, safe_result = _encode_bounded(result, descriptor.max_response_bytes, "System response")
            return safe_result
        finally:
            with self._condition:
                self._active -= 1
                if self._active == 0:
                    self._condition.notify_all()

    def close(self):
        """Reject new calls and wait for admitted calls; does not close host-owned adapter."""
        with self._condition:
            self._closed = True
            while self._active:
                self._condition.wait()
