"""Observe the actual client decisions during the disposable Docker scenario."""
import hashlib
import itertools
import json
import re
import sys
from time import monotonic
from urllib.error import HTTPError, URLError

from control_plane_kit_servers_cpk_server.client import TopologyClient
from control_plane_kit_servers_cpk_server.client.transport import PublicHttpTransport
from control_plane_kit_servers_cpk_server.client.workflow import _response_is_bound
from unlisted_controller_host import DiagnosticApplicationBoundary


_EXECUTE = "command.deployment.execute"
_SEQUENCE = itertools.count(1)
_STATUSES = {"progressed", "completed", "running", "claimed", "succeeded", "failed",
             "blocked", "in-flight", "uncertain", "unsupported", "authorization-denied"}


def _key(payload):
    return hashlib.sha256(payload["idempotency_key"].encode()).hexdigest()[:16]


def _emit(stage, key, **fields):
    print(json.dumps({"docker_execute": stage, "key_hash": key, **fields}), flush=True)


def _status(value):
    return value if isinstance(value, str) and value in _STATUSES else "unclassified"


class ObservedExecutionBoundary(DiagnosticApplicationBoundary):
    async def dispatch_async(self, request):
        if request.route_id != _EXECUTE:
            return await super().dispatch_async(request)
        key = _key(request.payload)
        started = monotonic()
        _emit("server-received", key)
        try:
            result = await super().dispatch_async(request)
        except Exception:
            _emit("server-exception", key, elapsed_s=round(monotonic() - started, 3))
            raise
        activity = result.get("activity_id")
        next_activity = activity if isinstance(activity, str) and re.fullmatch(r"[a-z-]{1,64}:[0-9a-f]{16,64}", activity) else None
        _emit("server-result", key, elapsed_s=round(monotonic() - started, 3), next_activity=next_activity,
              coordinator=_status(result.get("coordinator_status")), run=_status(result.get("run_status")))
        return result


def _observe_call(frame, event, arg):
    # Observe the original exception before the real transport sanitizes it and
    # the actual boolean returned by the client's validator. No request is replayed.
    if frame.f_code not in (PublicHttpTransport.call.__code__, _response_is_bound.__code__):
        return None
    if frame.f_locals["route_id"] != _EXECUTE:
        return None
    frame.f_trace_lines = False
    if frame.f_code is _response_is_bound.__code__:
        key = _key(frame.f_locals["body"])

        def binding(frame, event, value):
            if event == "return":
                fields = {}
                if value is not True:
                    response = frame.f_locals["response"]
                    effects = response.get("effects_attempted")
                    fields = {
                        "coordinator": _status(response.get("coordinator_status")),
                        "run": _status(response.get("run_status")),
                        "run_matches": response.get("run_id") == frame.f_locals["pending"]["path_parameters"]["run_id"],
                        "effects": effects if type(effects) is int and 0 <= effects <= 1 else "out-of-range",
                        "activity_supplied": response.get("activity_id") is not None,
                    }
                _emit("reply-binding", key, accepted=value is True, **fields)
            return binding

        return binding

    key = _key(frame.f_locals["payload"])
    started = monotonic()
    outcome = "transport-error"
    http_status = None
    _emit("request", key, sequence=next(_SEQUENCE), timeout_s=frame.f_locals["self"].timeout_seconds)

    def transport(frame, event, value):
        nonlocal outcome, http_status
        if event == "exception":
            error = value[1]
            if isinstance(error, TimeoutError) or (isinstance(error, URLError) and isinstance(error.reason, TimeoutError)):
                outcome = "timeout"
            elif isinstance(error, HTTPError):
                outcome, http_status = "http-error", error.code
            elif isinstance(error, OSError):
                outcome = "io-error"
        elif event == "return":
            if isinstance(value, dict):
                outcome = "decoded-reply"
            response = frame.f_locals.get("response")
            if response is not None:
                http_status = response.status
            _emit("transport", key, elapsed_s=round(monotonic() - started, 3),
                  outcome=outcome, http_status=http_status)
        return transport

    return transport


class ObservedTopologyClient(TopologyClient):
    def apply(self, *args, **kwargs):
        # Only this worker thread is traced. Provider and server timing run independently.
        if sys.gettrace() is not None:
            raise RuntimeError("Docker execution observer requires an untraced client thread")
        sys.settrace(_observe_call)
        try:
            return super().apply(*args, **kwargs)
        finally:
            sys.settrace(None)
