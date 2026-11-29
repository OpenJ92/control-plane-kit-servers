"""Source-built and immutable published Hello have distinct provenance owners."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import httpx

from live_wrapper_artifacts import _require_hello_provenance, _transport_error_category, _wait_for_gateway_listener


class GatewayListenerDeadlineTests(unittest.TestCase):
    def test_response_must_complete_within_remaining_window(self):
        for end, accepted in ((29.99, True), (30, False), (30.01, False)):
            with self.subTest(end=end):
                now = 0
                def reload():
                    nonlocal now
                    now = 28

                def response(origin, timeout):
                    nonlocal now
                    self.assertEqual(timeout, 2)
                    now = end
                    return "401"

                gateway = Mock(status="running", reload=reload)
                with patch("live_wrapper_artifacts.time.monotonic", lambda: now), \
                     patch("live_wrapper_artifacts._listener_status", response), \
                     patch("live_wrapper_artifacts._gateway_cutoff_observations", return_value={}) as diagnostics:
                    if accepted:
                        self.assertEqual(_wait_for_gateway_listener(gateway, "net")["poll"], 1)
                        diagnostics.assert_not_called()
                    else:
                        with self.assertRaisesRegex(AssertionError, "role=gateway readiness=401"):
                            _wait_for_gateway_listener(gateway, "net")
                        diagnostics.assert_called_once_with(gateway, "net", end)

    def test_last_sleep_uses_only_remaining_budget(self):
        now = 0
        def response(*_):
            nonlocal now
            now = 29.875
            return "503"

        def sleep(seconds):
            nonlocal now
            self.assertEqual(seconds, 0.125)
            now += seconds

        gateway = Mock(status="running")
        with patch("live_wrapper_artifacts.time.monotonic", lambda: now), \
             patch("live_wrapper_artifacts.time.sleep", sleep), \
             patch("live_wrapper_artifacts._listener_status", response), \
             patch("live_wrapper_artifacts._gateway_cutoff_observations", return_value={}):
            with self.assertRaisesRegex(AssertionError, "role=gateway readiness=503 polls=1"):
                _wait_for_gateway_listener(gateway, "net")


class WrapperArtifactProvenanceTests(unittest.TestCase):
    def test_transport_diagnostics_use_fixed_categories_without_request_or_error_values(self):
        canary = "synthetic-private-diagnostic-canary"
        request = httpx.Request("GET", "http://fixture.invalid/" + canary,
                                headers={"Authorization": "Bearer " + canary})
        for error, expected in (
            (httpx.ConnectTimeout(canary, request=request), "connect-timeout"),
            (httpx.ConnectError(canary, request=request), "connect-error"),
            (httpx.TransportError(canary, request=request), "transport-error"),
        ):
            category = _transport_error_category(error)
            self.assertEqual(category, expected)
            self.assertNotIn(canary, category)
            self.assertLess(len(category), 32)

    def setUp(self):
        upstreams = json.loads((Path(__file__).resolve().parents[3] /
            "coordinates/server-products.json").read_text())["upstreams"]
        self.source = {
            "control-plane-kit-core": "https://github.com/OpenJ92/control-plane-kit/archive/"
                + upstreams["control_plane_kit_core_commit"] + ".zip",
            "control-plane-kit-server-sdk": "https://github.com/OpenJ92/control-plane-kit-server-sdk/archive/"
                + upstreams["control_plane_kit_server_sdk_commit"] + ".zip",
        }
        self.published = {
            "control-plane-kit-core": "https://github.com/OpenJ92/control-plane-kit/archive/9861e536e79314005499ae07379f627bfb1599a2.zip",
            "control-plane-kit-server-sdk": "https://github.com/OpenJ92/control-plane-kit-server-sdk/archive/d4e7c4d91c054f139e2971774ae5e37fc741262d.zip",
        }

    def test_each_mode_requires_its_own_tuple_and_rejects_cross_use(self):
        self.assertNotEqual(self.source, self.published)
        for mode, accepted, other in (
            ("source-built", self.source, self.published),
            ("published-digest", self.published, self.source),
        ):
            with self.subTest(mode=mode):
                _require_hello_provenance(accepted, mode=mode)
                with self.assertRaises(AssertionError):
                    _require_hello_provenance(other, mode=mode)

    def test_partial_extra_or_substituted_provenance_and_unknown_mode_refuse(self):
        for mode, expected in (("source-built", self.source), ("published-digest", self.published)):
            for candidate in ({}, {**expected, "extra": "unexpected"},
                    {**expected, "control-plane-kit-core": self.source["control-plane-kit-server-sdk"]}):
                with self.subTest(mode=mode, keys=tuple(candidate)):
                    with self.assertRaises(AssertionError):
                        _require_hello_provenance(candidate, mode=mode)
        with self.assertRaises(AssertionError):
            _require_hello_provenance(self.source, mode="unqualified")
