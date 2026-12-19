"""Sandboxed permission-state management for the Thangix standard library.

This module deliberately does not call operating-system permission APIs.
"""
import json
import os
from pathlib import Path


PERMISSIONS = (
    "camera",
    "microphone",
    "files",
    "storage",
    "notifications",
    "vibration",
    "gamepad",
    "location",
    "bluetooth",
)
STATUSES = ("granted", "denied", "prompt", "pending", "blocked")
PERSISTED_STATUSES = frozenset(("denied", "pending", "blocked"))
MAX_RATIONALE_LENGTH = 256
MAX_PERMISSION_COUNT = 64
MAX_STATE_BYTES = 16_384


def _error(message, code, hint):
    from .stdlib import StandardLibraryError
    return StandardLibraryError(message, code=code, hint=hint)


def _arity(name, arguments, minimum, maximum=None):
    maximum = minimum if maximum is None else maximum
    if not minimum <= len(arguments) <= maximum:
        expected = str(minimum) if minimum == maximum else f"{minimum} to {maximum}"
        raise _error(
            f"right.{name}() expects {expected} argument(s), got {len(arguments)}",
            "E3002",
            f"Pass {expected} argument(s) to right.{name}().",
        )


def _string(name, value):
    if type(value) is not str:
        raise _error(
            f"right.{name}() requires a string",
            "E3003",
            "Pass a string value.",
        )


class PermissionManager:
    """Headless permission manager; requests remain pending unless a test backend decides."""

    def __init__(self, file_root=None, output=print, mode="headless", test_mode=False):
        self.file_root = Path(file_root or Path.cwd()).resolve()
        self.output = output
        self.mode = mode
        self.test_mode = bool(test_mode)
        self._states = {}
        self._loaded = False

    @staticmethod
    def _permission(name):
        _string("permission", name)
        if name not in PERMISSIONS:
            raise _error(
                f"Unknown permission '{name}'",
                "E3004",
                "Use one of: " + ", ".join(PERMISSIONS) + ".",
            )
        return name

    def _state_path(self, create=False):
        data_root = self.file_root / ".thangix_data"
        system_root = data_root / ".thangix_system"
        state_path = system_root / "right_permissions.json"

        try:
            if data_root.is_symlink():
                raise _error(
                    "Thangix data directory cannot be a symbolic link",
                    "E3007",
                    "Use the regular .thangix_data directory created by Thangix.",
                )
            if create:
                data_root.mkdir(parents=True, exist_ok=True)
            if not data_root.exists():
                return None
            if not data_root.is_dir():
                raise _error(
                    "Thangix data path must be a directory",
                    "E3007",
                    "Use a directory named .thangix_data for sandboxed state.",
                )
            resolved_data = data_root.resolve()
            resolved_data.relative_to(self.file_root)

            if system_root.is_symlink():
                raise _error(
                    "Thangix system-state directory cannot be a symbolic link",
                    "E3007",
                    "Remove the symbolic link and let Thangix create its reserved state directory.",
                )
            if create:
                system_root.mkdir(exist_ok=True)
            if not system_root.exists():
                return None
            if not system_root.is_dir():
                raise _error(
                    "Thangix system-state path must be a directory",
                    "E3007",
                    "Remove the conflicting file and let Thangix create .thangix_system.",
                )

            resolved_system = system_root.resolve()
            resolved_system.relative_to(resolved_data)
            if state_path.is_symlink():
                raise _error(
                    "Permission state file cannot be a symbolic link",
                    "E3007",
                    "Remove the symbolic link and let Thangix recreate the permission state file.",
                )
            resolved_state = state_path.resolve()
            resolved_state.relative_to(resolved_system)
            return resolved_state
        except OSError:
            raise _error(
                "Unable to access the sandboxed permission state path",
                "E3008",
                "Check read and write access to .thangix_data/.thangix_system.",
            ) from None
        except Exception as error:
            if getattr(error, "code", None):
                raise
            raise _error(
                "Unable to resolve the sandboxed permission state path",
                "E3007",
                "Keep permission state inside .thangix_data/.thangix_system.",
            ) from None

    def _load(self):
        if self._loaded:
            return
        if self.test_mode:
            self._loaded = True
            return
        path = self._state_path()
        if path is None or not path.exists():
            self._loaded = True
            return
        try:
            if path.stat().st_size > MAX_STATE_BYTES:
                raise _error(
                    "Permission state exceeds the 16 KB limit",
                    "E3009",
                    "Reset the Thangix permission state and keep it below 16 KB.",
                )
            data = json.loads(path.read_text(encoding="utf-8"))
            if type(data) is not dict or len(data) > len(PERMISSIONS):
                raise ValueError("invalid permission-state object")
            for name, status in data.items():
                if name not in PERMISSIONS or status not in STATUSES:
                    raise ValueError("unknown permission or status")
                # A persisted record can never establish a grant.
                if status in PERSISTED_STATUSES:
                    self._states[name] = status
        except (OSError, UnicodeError):
            raise _error(
                "Unable to read the sandboxed permission state",
                "E3008",
                "Check the reserved Thangix state directory or reset the test sandbox.",
            ) from None
        except (ValueError, TypeError, RecursionError):
            raise _error(
                "Permission state contains invalid JSON or values",
                "E3006",
                "Reset the permission state; only known permission names and statuses are valid.",
            ) from None
        self._loaded = True

    def _save(self):
        if self.test_mode:
            return
        path = self._state_path(create=True)
        if path is None:
            raise _error(
                "Unable to create the sandboxed permission state directory",
                "E3008",
                "Check write access to the Thangix .thangix_data directory.",
            )
        data = {
            name: status
            for name, status in sorted(self._states.items())
            if status in PERSISTED_STATUSES
        }
        payload = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
        if len(payload) > MAX_STATE_BYTES:
            raise _error(
                "Permission state exceeds the 16 KB limit",
                "E3009",
                "Keep the permission state below 16 KB.",
            )
        temporary = path.with_name("right_permissions.tmp")
        try:
            if temporary.is_symlink():
                raise _error(
                    "Permission state temporary file cannot be a symbolic link",
                    "E3007",
                    "Remove the symbolic link and retry the permission operation.",
                )
            temporary.write_bytes(payload)
            os.replace(temporary, path)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise _error(
                "Unable to save the sandboxed permission state",
                "E3008",
                "Check write access to .thangix_data/.thangix_system.",
            ) from None

    def get(self, name):
        if name == "mode":
            return self.mode
        raise _error(f"Module 'right' has no member '{name}'", "E3001", "Use right.mode or a documented right function.")

    def call(self, name, arguments):
        if name in ("status", "check"):
            _arity(name, arguments, 1)
            return self.status(arguments[0])
        if name == "request":
            _arity(name, arguments, 1, 2)
            return self.request(arguments[0], arguments[1] if len(arguments) == 2 else "")
        if name == "request_many":
            _arity(name, arguments, 1, 2)
            return self.request_many(arguments[0], arguments[1] if len(arguments) == 2 else "")
        if name == "list":
            _arity(name, arguments, 0)
            return self.list_permissions()
        raise _error(f"Unknown right function '{name}'", "E3001", "Use status, check, request, request_many, or list.")

    def status(self, permission):
        permission = self._permission(permission)
        self._load()
        return self._states.get(permission, "prompt")

    def check(self, permission):
        return self.status(permission)

    def list_permissions(self):
        self._load()
        return [
            {"permission": name, "status": self._states.get(name, "prompt")}
            for name in PERMISSIONS
        ]

    def request(self, permission, rationale=""):
        permission = self._permission(permission)
        _string("request rationale", rationale)
        if len(rationale) > MAX_RATIONALE_LENGTH:
            raise _error(
                "Permission rationale exceeds 256 characters",
                "E3009",
                "Keep the permission rationale at or below 256 characters.",
            )
        self._load()
        current = self._states.get(permission, "prompt")
        if current not in ("granted", "blocked"):
            self._states[permission] = "pending"
            self._save()
            current = "pending"

        rationale_line = rationale if rationale else "(not provided)"
        message = (
            "[THANGIX PERMISSION REQUEST]\n"
            f"Permission: {permission}\n"
            f"Reason: {rationale_line}\n"
            f"Mode: {self.mode}\n"
            f"Status: {current}\n"
            "No operating-system permission was granted by this request."
        )
        try:
            self.output(message)
        except OSError:
            raise _error(
                "right.request(): permission prompt output is unavailable",
                "E3005",
                "Run in an environment that accepts standard output.",
            ) from None
        return {
            "permission": permission,
            "status": current,
            "granted": current == "granted",
            "mode": self.mode,
        }

    def request_many(self, permissions, rationale=""):
        if type(permissions) is not list:
            raise _error(
                "right.request_many() requires an array of permission names",
                "E3003",
                "Pass an array containing permission-name strings.",
            )
        if len(permissions) > MAX_PERMISSION_COUNT:
            raise _error(
                "Permission request list exceeds 64 entries",
                "E3009",
                "Request no more than 64 permissions at once.",
            )
        _string("request rationale", rationale)
        if len(rationale) > MAX_RATIONALE_LENGTH:
            raise _error(
                "Permission rationale exceeds 256 characters",
                "E3009",
                "Keep the permission rationale at or below 256 characters.",
            )
        validated = [self._permission(name) for name in permissions]
        return [self.request(name, rationale) for name in validated]


class MockPermissionBackend(PermissionManager):
    """Test-only backend. Decisions are in-memory and never persisted."""

    def __init__(self, file_root=None, output=lambda _message: None):
        super().__init__(file_root=file_root, output=output, mode="mock", test_mode=True)

    def set_status(self, permission, status):
        permission = self._permission(permission)
        if status not in STATUSES:
            raise _error(
                f"Unknown permission status '{status}'",
                "E3004",
                "Use granted, denied, prompt, pending, or blocked.",
            )
        self._states[permission] = status

    def revoke(self, permission):
        self.set_status(permission, "denied")

    def reset(self, permission=None):
        if permission is None:
            self._states.clear()
            return
        permission = self._permission(permission)
        self._states.pop(permission, None)
