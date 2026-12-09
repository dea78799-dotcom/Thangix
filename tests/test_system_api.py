import threading
import time
import unittest

from thangix.system_api import (
    CapabilityManager,
    OperationDescriptor,
    SystemAPI,
    SystemAPIError,
)


class RecordingAdapter:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def execute(self, operation, request):
        self.calls.append((operation, request))
        if self.error is not None:
            raise self.error
        if callable(self.result):
            return self.result(operation, request)
        return self.result


def descriptor(**overrides):
    values = {
        "name": "fs.read",
        "version": 1,
        "capability": "system.fs.read",
        "request_fields": (("path", str),),
        "response_types": (str,),
        "max_request_bytes": 128,
        "max_response_bytes": 128,
    }
    values.update(overrides)
    return OperationDescriptor(**values)


class CapabilityManagerTests(unittest.TestCase):
    def test_capabilities_are_denied_by_default(self):
        manager = CapabilityManager()
        self.assertFalse(manager.allows("system.fs.read"))
        with self.assertRaises(SystemAPIError) as caught:
            manager.require("system.fs.read")
        self.assertEqual(caught.exception.code, "E4003")

    def test_grant_and_revoke_are_immediate(self):
        manager = CapabilityManager()
        manager.grant("system.fs.read")
        self.assertTrue(manager.allows("system.fs.read"))
        manager.revoke("system.fs.read")
        self.assertFalse(manager.allows("system.fs.read"))

    def test_grants_are_immutable_snapshots(self):
        manager = CapabilityManager(["system.fs.read"])
        grants = manager.grants
        manager.grant("system.fs.write")
        self.assertEqual(grants, frozenset({"system.fs.read"}))
        self.assertEqual(manager.grants, frozenset({"system.fs.read", "system.fs.write"}))

    def test_invalid_capability_names_are_rejected(self):
        for value in ("", "System.FS.READ", "../system.fs.read", 42):
            with self.subTest(value=value), self.assertRaises(ValueError):
                CapabilityManager([value])

    def test_string_is_not_accepted_as_grant_collection(self):
        with self.assertRaises(ValueError):
            CapabilityManager("system.fs.read")


class SystemAPIContractTests(unittest.TestCase):
    def make_api(self, *, result="ok", grants=("system.fs.read",), **kwargs):
        adapter = RecordingAdapter(result=result)
        api = SystemAPI(
            adapter,
            [descriptor()],
            CapabilityManager(grants),
            **kwargs,
        )
        return api, adapter

    def test_registered_operation_invokes_adapter_with_validated_copy(self):
        api, adapter = self.make_api()
        request = {"path": "notes.txt"}
        self.assertEqual(api.invoke("fs.read", request), "ok")
        self.assertEqual(adapter.calls, [("fs.read", request)])
        self.assertIsNot(adapter.calls[0][1], request)

    def test_unknown_operation_is_rejected_before_adapter(self):
        api, adapter = self.make_api()
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.delete", {"path": "notes.txt"})
        self.assertEqual(caught.exception.code, "E4001")
        self.assertEqual(adapter.calls, [])

    def test_capability_is_checked_on_every_call(self):
        manager = CapabilityManager(["system.fs.read"])
        adapter = RecordingAdapter("ok")
        api = SystemAPI(adapter, [descriptor()], manager)
        self.assertEqual(api.invoke("fs.read", {"path": "a"}), "ok")
        manager.revoke("system.fs.read")
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.read", {"path": "b"})
        self.assertEqual(caught.exception.code, "E4003")
        self.assertEqual(len(adapter.calls), 1)

    def test_missing_and_extra_request_fields_are_rejected(self):
        api, adapter = self.make_api()
        for request in ({}, {"path": "a", "extra": 1}):
            with self.subTest(request=request), self.assertRaises(SystemAPIError) as caught:
                api.invoke("fs.read", request)
            self.assertEqual(caught.exception.code, "E4002")
        self.assertEqual(adapter.calls, [])

    def test_boolean_does_not_pass_integer_field_validation(self):
        api = SystemAPI(
            RecordingAdapter("ok"),
            [descriptor(request_fields=(("count", int),))],
            CapabilityManager(["system.fs.read"]),
        )
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.read", {"count": True})
        self.assertEqual(caught.exception.code, "E4002")

    def test_request_size_is_bounded(self):
        api, adapter = self.make_api()
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.read", {"path": "x" * 200})
        self.assertEqual(caught.exception.code, "E4006")
        self.assertEqual(adapter.calls, [])

    def test_nested_non_json_values_and_non_string_keys_are_rejected(self):
        api = SystemAPI(
            RecordingAdapter("ok"),
            [descriptor(request_fields=(("payload", dict),))],
            CapabilityManager(["system.fs.read"]),
        )
        for payload in ({"nested": (1, 2)}, {1: "not-a-string-key"}):
            with self.subTest(payload=payload), self.assertRaises(SystemAPIError) as caught:
                api.invoke("fs.read", {"payload": payload})
            self.assertEqual(caught.exception.code, "E4002")

    def test_cyclic_request_is_rejected(self):
        api = SystemAPI(
            RecordingAdapter("ok"),
            [descriptor(request_fields=(("payload", list),))],
            CapabilityManager(["system.fs.read"]),
        )
        cyclic = []
        cyclic.append(cyclic)
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.read", {"payload": cyclic})
        self.assertEqual(caught.exception.code, "E4002")

    def test_invalid_adapter_result_type_is_rejected(self):
        api, _ = self.make_api(result=42)
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.read", {"path": "a"})
        self.assertEqual(caught.exception.code, "E4002")

    def test_response_size_is_bounded(self):
        api, _ = self.make_api(result="x" * 200)
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.read", {"path": "a"})
        self.assertEqual(caught.exception.code, "E4006")

    def test_adapter_exception_is_normalized_without_leaking_details(self):
        api = SystemAPI(
            RecordingAdapter(error=OSError("secret/path/private")),
            [descriptor()],
            CapabilityManager(["system.fs.read"]),
        )
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.read", {"path": "a"})
        self.assertEqual(caught.exception.code, "E4004")
        self.assertNotIn("secret", str(caught.exception))

    def test_unsupported_adapter_operation_has_distinct_error(self):
        api = SystemAPI(
            RecordingAdapter(error=NotImplementedError("host detail")),
            [descriptor()],
            CapabilityManager(["system.fs.read"]),
        )
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.read", {"path": "a"})
        self.assertEqual(caught.exception.code, "E4007")
        self.assertNotIn("host detail", str(caught.exception))

    def test_call_limit_counts_attempts_that_reach_admission(self):
        api, adapter = self.make_api(max_calls=1)
        self.assertEqual(api.invoke("fs.read", {"path": "a"}), "ok")
        with self.assertRaises(SystemAPIError) as caught:
            api.invoke("fs.read", {"path": "b"})
        self.assertEqual(caught.exception.code, "E4006")
        self.assertEqual(len(adapter.calls), 1)

    def test_concurrency_limit_rejects_excess_call(self):
        entered = threading.Event()
        release = threading.Event()

        def block(_operation, _request):
            entered.set()
            release.wait(2)
            return "ok"

        api, _ = self.make_api(result=block, max_concurrent_calls=1)
        worker = threading.Thread(target=lambda: api.invoke("fs.read", {"path": "a"}))
        worker.start()
        self.assertTrue(entered.wait(1))
        try:
            with self.assertRaises(SystemAPIError) as caught:
                api.invoke("fs.read", {"path": "b"})
            self.assertEqual(caught.exception.code, "E4006")
        finally:
            release.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())

    def test_close_waits_for_active_call_and_rejects_new_calls(self):
        entered = threading.Event()
        release = threading.Event()
        close_returned = threading.Event()

        def block(_operation, _request):
            entered.set()
            release.wait(2)
            return "ok"

        api, _ = self.make_api(result=block)
        worker = threading.Thread(target=lambda: api.invoke("fs.read", {"path": "a"}))
        worker.start()
        self.assertTrue(entered.wait(1))

        closer = threading.Thread(target=lambda: (api.close(), close_returned.set()))
        closer.start()
        time.sleep(0.03)
        self.assertFalse(close_returned.is_set())
        release.set()
        worker.join(2)
        closer.join(2)
        self.assertTrue(close_returned.is_set())
        self.assertTrue(api.closed)
        with self.assertRaises(SystemAPIError):
            api.invoke("fs.read", {"path": "b"})

    def test_descriptor_rejects_duplicate_or_invalid_fields(self):
        with self.assertRaises(ValueError):
            descriptor(request_fields=(("path", str), ("path", str)))
        with self.assertRaises(ValueError):
            descriptor(request_fields=(("../path", str),))

    def test_duplicate_operation_registration_is_rejected(self):
        adapter = RecordingAdapter("ok")
        with self.assertRaises(ValueError):
            SystemAPI(adapter, [descriptor(), descriptor()], CapabilityManager(["system.fs.read"]))

    def test_api_does_not_close_host_owned_adapter(self):
        adapter = RecordingAdapter("ok")
        api = SystemAPI(adapter, [descriptor()], CapabilityManager(["system.fs.read"]))
        api.close()
        self.assertTrue(callable(adapter.execute))
        self.assertEqual(adapter.calls, [])


if __name__ == "__main__":
    unittest.main()
