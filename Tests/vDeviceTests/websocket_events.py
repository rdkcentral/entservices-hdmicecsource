import itertools
import json
import os
import time
from collections import deque
from urllib.parse import urlsplit, urlunsplit

from utils import JsonRpcError, WPEFRAMEWORK_JSONRPC_URL


DEFAULT_CALLSIGN = "org.rdk.HdmiCecSource"
DEFAULT_API_VERSION = 1


class JsonRpcEventTimeout(JsonRpcError):
    """No matching event arrived before the wait timeout expired."""


def _websocket_module():
    """Return websocket-client when installed, else the stdlib fallback client."""
    try:
        import websocket
    except ImportError:
        websocket = None
    # A different "websocket" package, or a test stub, may lack this API.
    if websocket is not None and hasattr(websocket, "create_connection"):
        return websocket
    import stdlib_websocket
    return stdlib_websocket


websocket = _websocket_module()


def _resolve_websocket_url(url=None):
    configured_url = (
        url
        or os.environ.get("WPEFRAMEWORK_WEBSOCKET_URL")
        or WPEFRAMEWORK_JSONRPC_URL
    )
    try:
        parsed = urlsplit(configured_url)
    except ValueError as exc:
        raise JsonRpcError(f"Invalid WebSocket endpoint: {exc}") from exc

    scheme = parsed.scheme.lower()
    if scheme == "http":
        scheme = "ws"
    elif scheme == "https":
        scheme = "wss"
    elif scheme not in ("ws", "wss"):
        raise JsonRpcError(
            "WebSocket endpoint must use ws://, wss://, http://, or https://"
        )
    if not parsed.netloc:
        raise JsonRpcError("WebSocket endpoint must include a host")
    if parsed.fragment:
        raise JsonRpcError("WebSocket endpoint must not include a URL fragment")

    return urlunsplit(
        (scheme, parsed.netloc, parsed.path or "/jsonrpc", parsed.query, "")
    )


class JsonRpcEventClient:
    """Persistent JSON-RPC WebSocket client for Thunder event subscriptions."""

    def __init__(
        self,
        url=None,
        callsign=DEFAULT_CALLSIGN,
        api_version=DEFAULT_API_VERSION,
        timeout=10,
        headers=None,
    ):
        if not isinstance(callsign, str) or not callsign:
            raise ValueError("callsign must be a non-empty string")
        if type(api_version) is not int or api_version < 1:
            raise ValueError("api_version must be a positive integer")
        self._validate_timeout(timeout)
        if headers is not None and not isinstance(headers, (list, tuple)):
            raise ValueError("headers must be a list or tuple of header strings")

        self.url = _resolve_websocket_url(url)
        self.callsign = callsign
        self.api_version = api_version
        self.timeout = timeout
        self.headers = list(headers) if headers is not None else None
        self._connection = None
        self._request_ids = itertools.count(1)
        self._subscription_ids = itertools.count(1)
        self._subscriptions = {}
        self._notifications = deque()

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False

    def connect(self):
        if self._connection is not None:
            return
        try:
            self._connection = websocket.create_connection(
                self.url,
                timeout=self.timeout,
                header=self.headers,
            )
        except (websocket.WebSocketException, OSError) as exc:
            raise JsonRpcError(
                f"Could not connect to Thunder WebSocket at {self.url}: {exc}"
            ) from exc

    def close(self):
        if self._connection is None:
            return
        connection = self._connection
        self._connection = None
        self._subscriptions.clear()
        self._notifications.clear()
        try:
            connection.close()
        except (websocket.WebSocketException, OSError) as exc:
            raise JsonRpcError(f"Could not close the Thunder WebSocket: {exc}") from exc

    def register(self, event_name, subscription_id=None, timeout=None):
        self._validate_event_name(event_name)
        self._require_connection()
        if event_name in self._subscriptions:
            raise JsonRpcError(f"Already registered for event {event_name!r}")

        if subscription_id is None:
            subscription_id = (
                f"vdevice-{event_name}-{next(self._subscription_ids)}"
            )
        if not isinstance(subscription_id, str) or not subscription_id:
            raise ValueError("subscription_id must be a non-empty string")

        result = self._send_request(
            "register",
            {"event": event_name, "id": subscription_id},
            timeout=timeout,
        )
        self._require_successful_registration("register", event_name, result)
        self._subscriptions[event_name] = subscription_id
        return subscription_id

    def unregister(self, event_name, timeout=None):
        self._validate_event_name(event_name)
        self._require_connection()
        if event_name not in self._subscriptions:
            raise JsonRpcError(f"Not registered for event {event_name!r}")

        subscription_id = self._subscriptions[event_name]
        result = self._send_request(
            "unregister",
            {"event": event_name, "id": subscription_id},
            timeout=timeout,
        )
        self._require_successful_registration("unregister", event_name, result)
        del self._subscriptions[event_name]

    def wait_for_event(self, event_name, predicate=None, timeout=None):
        self._validate_event_name(event_name)
        self._require_connection()
        if event_name not in self._subscriptions:
            raise JsonRpcError(
                f"Register for event {event_name!r} before waiting for it"
            )
        if predicate is not None and not callable(predicate):
            raise ValueError("predicate must be callable")

        wait_timeout = self.timeout if timeout is None else timeout
        self._validate_timeout(wait_timeout)
        deadline = time.monotonic() + wait_timeout
        last_matching_notification = None

        while True:
            for _ in range(len(self._notifications)):
                notification = self._notifications.popleft()
                if self._matches_event(notification, event_name):
                    if predicate is None or predicate(notification):
                        return notification
                    last_matching_notification = notification
                else:
                    self._notifications.append(notification)

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break

            notification = self._receive_message(remaining)
            if notification is None:
                continue
            if self._matches_event(notification, event_name):
                if predicate is None or predicate(notification):
                    return notification
                last_matching_notification = notification
            else:
                self._notifications.append(notification)

        details = ""
        if last_matching_notification is not None:
            details = (
                "; last notification for that event: "
                f"{json.dumps(last_matching_notification, sort_keys=True)}"
            )
        raise JsonRpcEventTimeout(
            f"Did not receive event {event_name!r} within {wait_timeout}s{details}"
        )

    def expect_no_event(self, event_name, timeout=None):
        self._validate_event_name(event_name)
        self._require_connection()
        if event_name not in self._subscriptions:
            raise JsonRpcError(
                f"Register for event {event_name!r} before checking for its absence"
            )

        wait_timeout = self.timeout if timeout is None else timeout
        self._validate_timeout(wait_timeout)
        deadline = time.monotonic() + wait_timeout

        for _ in range(len(self._notifications)):
            notification = self._notifications.popleft()
            if self._matches_event(notification, event_name):
                raise JsonRpcError(
                    f"Unexpected event {event_name!r}: "
                    f"{json.dumps(notification, sort_keys=True)}"
                )
            self._notifications.append(notification)

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return True

            notification = self._receive_message(remaining)
            if notification is None:
                return True
            if self._matches_event(notification, event_name):
                raise JsonRpcError(
                    f"Unexpected event {event_name!r}: "
                    f"{json.dumps(notification, sort_keys=True)}"
                )
            if not isinstance(notification.get("method"), str):
                raise JsonRpcError(
                    "Received an unexpected WebSocket response while checking "
                    f"for event {event_name!r}: "
                    f"{json.dumps(notification, sort_keys=True)}"
                )
            self._notifications.append(notification)

    def _send_request(self, operation, params, timeout=None):
        connection = self._require_connection()
        wait_timeout = self.timeout if timeout is None else timeout
        self._validate_timeout(wait_timeout)
        request_id = next(self._request_ids)
        request = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": f"{self.callsign}.{self.api_version}.{operation}",
            "params": params,
        }
        try:
            connection.send(json.dumps(request))
        except (websocket.WebSocketException, OSError) as exc:
            raise JsonRpcError(
                f"{request['method']}: WebSocket send failed: {exc}"
            ) from exc

        deadline = time.monotonic() + wait_timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            response = self._receive_message(remaining)
            if response is None:
                continue
            if response.get("id") == request_id:
                if "error" in response:
                    raise JsonRpcError(
                        f"{request['method']}: JSON-RPC error "
                        f"{json.dumps(response['error'], sort_keys=True)}"
                    )
                if "result" not in response:
                    raise JsonRpcError(
                        f"{request['method']}: response is missing 'result'"
                    )
                return response["result"]
            if isinstance(response.get("method"), str):
                self._notifications.append(response)
                continue
            raise JsonRpcError(
                f"{request['method']}: received an unexpected WebSocket response "
                f"{json.dumps(response, sort_keys=True)}"
            )

        raise JsonRpcError(
            f"{request['method']}: no JSON-RPC response within {wait_timeout}s"
        )

    def _receive_message(self, timeout):
        connection = self._require_connection()
        if timeout <= 0:
            return None
        try:
            connection.settimeout(timeout)
            raw_message = connection.recv()
        except websocket.WebSocketTimeoutException:
            return None
        except (websocket.WebSocketException, OSError) as exc:
            raise JsonRpcError(f"Thunder WebSocket receive failed: {exc}") from exc

        if not raw_message:
            raise JsonRpcError("Thunder closed the WebSocket connection")
        try:
            message = json.loads(raw_message)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise JsonRpcError(f"Received invalid WebSocket JSON: {exc}") from exc
        if not isinstance(message, dict):
            raise JsonRpcError("Received a non-object JSON-RPC WebSocket message")
        return message

    def _matches_event(self, notification, event_name):
        method = notification.get("method")
        if isinstance(method, str):
            subscription_id = self._subscriptions.get(event_name)
            if subscription_id and method == f"{subscription_id}.{event_name}":
                return True
            if method == event_name:
                return True
            if (
                method.startswith(f"{self.callsign}.")
                and method.rsplit(".", 1)[-1] == event_name
            ):
                return True

        if notification.get("event") == event_name:
            return True
        params = notification.get("params")
        return isinstance(params, dict) and params.get("event") == event_name

    @staticmethod
    def _require_successful_registration(operation, event_name, result):
        if type(result) is int and result == 0:
            return
        if result is True:
            return
        raise JsonRpcError(
            f"{operation} for event {event_name!r} failed: "
            f"expected result 0, got {result!r}"
        )

    @staticmethod
    def _validate_event_name(event_name):
        if not isinstance(event_name, str) or not event_name:
            raise ValueError("event_name must be a non-empty string")

    @staticmethod
    def _validate_timeout(timeout):
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or timeout <= 0
        ):
            raise ValueError("timeout must be a positive number")

    def _require_connection(self):
        if self._connection is None:
            raise JsonRpcError(
                "WebSocket is not connected; use connect() or a with statement"
            )
        return self._connection
