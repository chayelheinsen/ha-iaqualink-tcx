"""Patch iaqualink 0.8.0 TCX writes so Home Assistant uses the cloud payload.

iaqualink 0.8.0 sends TCX StateController frames with the desired-state
delta inlined next to ``clientToken``. The cloud expects
``{"state": {"desired": delta}}``.

This module replaces ``TcxStateSubscription._send_command_frame`` (inherited
by ``TcxSystem``) with a version that wraps the delta as
``{"state": {"desired": delta}}``. After the frame is sent, the helper waits
briefly for an optional cloud ack. Live TCX hardware often closes the
one-shot command socket without sending an ack, so a timeout or clean
disconnect after send is treated as success. Connect/send failures,
malformed acks, and explicit error frames still raise
``AqualinkServiceException``.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from httpx_ws import WebSocketDisconnect, WebSocketInvalidTypeReceived
from iaqualink.const import AQUALINK_WS_URL, WS_ACK_TIMEOUT
from iaqualink.exception import (
    AqualinkServiceException,
    AqualinkServiceUnauthorizedException,
)
from iaqualink.systems.tcx.system import TcxSystem
from iaqualink.systems.tcx.ws import TcxStateSubscription
from iaqualink.utils.reauth import send_with_reauth_retry
from iaqualink.utils.redact import redact_value
from iaqualink.utils.websockets import SERVICE_STATE_CONTROLLER, client_token

_LOGGER = logging.getLogger(__name__)

_PATCH_MARKER = "_ha_iaqualink_tcx_write_patch"
_ERROR_SERVICES = frozenset({"ErrorStreamer", "Error"})
_ERROR_PAYLOAD_KEYS = ("error", "errorMessage", "error_message", "message")
_ERROR_STATUS_VALUES = frozenset({"error", "failed", "failure"})


def apply_tcx_write_patch() -> None:
    """Install the TCX write-frame patch once per process.

    Safe to call on every config-entry setup and reload: a marker on the
    patched method prevents wrapping an already patched implementation.
    """
    current = TcxStateSubscription._send_command_frame
    if getattr(current, _PATCH_MARKER, False):
        # Keep TcxSystem bound to the same patched function even if a
        # reload re-imported this module after the library class stayed put.
        TcxSystem._send_command_frame = current
        return

    setattr(_patched_send_command_frame, _PATCH_MARKER, True)
    TcxStateSubscription._send_command_frame = _patched_send_command_frame
    TcxSystem._send_command_frame = _patched_send_command_frame
    _LOGGER.debug("Applied iaqualink 0.8.0 TCX write-frame patch")


async def _patched_send_command_frame(
    self: TcxStateSubscription,
    *,
    namespace: str,
    action: str,
    delta: dict[str, Any],
) -> None:
    """Send a wrapped TCX StateController frame and inspect any cloud ack.

    A missing optional ack returns cleanly so Home Assistant can refresh
    entity state. Explicit cloud error frames still raise.
    """
    frame = {
        "version": 1,
        "action": action,
        "namespace": namespace,
        "service": SERVICE_STATE_CONTROLLER,
        "target": self.serial,
        "payload": {
            "state": {"desired": delta},
            "clientToken": client_token(self.aqualink),
        },
    }
    ack = await _send_ws_frame_and_wait_for_ack(self.aqualink, frame)
    if ack is None:
        return
    error_detail = _ack_error_detail(ack)
    if error_detail is not None:
        _LOGGER.error(
            "TCX write failed for %s action %s: cloud error frame: %s",
            self.serial,
            action,
            error_detail,
        )
        raise AqualinkServiceException(
            f"TCX write failed for {self.serial} action {action}: {error_detail}"
        )


async def _send_ws_frame_and_wait_for_ack(
    client: Any,
    frame: dict[str, Any],
    *,
    ack_timeout: float = WS_ACK_TIMEOUT,
) -> dict[str, Any] | None:
    """Send a command frame and return the parsed ack when the cloud sends one.

    ``AqualinkClient.send_ws_frame`` in iaqualink 0.8.0 has the signature
    ``(url, frame, *, ack_timeout=WS_ACK_TIMEOUT) -> None``. It opens a
    one-shot WebSocket, best-effort waits for an ack, and swallows timeout
    and disconnect errors. This helper inspects a returned ack when one
    arrives. A timeout or clean disconnect after send returns ``None``.
    Connect/send failures, non-JSON acks, and non-object acks raise
    ``AqualinkServiceException``.
    """

    async def do_send() -> dict[str, Any] | None:
        raw_ack: str | None = None
        ack_missing = False
        try:
            async with client.ws_connect(AQUALINK_WS_URL) as ws:
                try:
                    await ws.send_text(json.dumps(frame))
                except AqualinkServiceUnauthorizedException:
                    raise
                except AqualinkServiceException:
                    raise
                except Exception as exc:
                    _LOGGER.error(
                        "TCX write failed for %s action %s: could not send command frame (%s)",
                        frame.get("target"),
                        frame.get("action"),
                        type(exc).__name__,
                    )
                    raise AqualinkServiceException(
                        "TCX write failed: could not send command frame"
                    ) from exc

                try:
                    raw_ack = await ws.receive_text(timeout=ack_timeout)
                except TimeoutError:
                    _LOGGER.debug(
                        "TCX write for %s action %s: no optional cloud ack within %.1fs",
                        frame.get("target"),
                        frame.get("action"),
                        ack_timeout,
                    )
                    ack_missing = True
                except WebSocketDisconnect:
                    _LOGGER.debug(
                        "TCX write for %s action %s: command socket closed after send without an ack",
                        frame.get("target"),
                        frame.get("action"),
                    )
                    ack_missing = True
                except WebSocketInvalidTypeReceived as exc:
                    _LOGGER.error(
                        "TCX write failed for %s action %s: cloud ack was not a text frame",
                        frame.get("target"),
                        frame.get("action"),
                    )
                    raise AqualinkServiceException(
                        "TCX write failed: cloud acknowledgement was not a text frame"
                    ) from exc
        except AqualinkServiceUnauthorizedException:
            raise
        except AqualinkServiceException:
            raise
        except Exception as exc:
            # A timeout or clean disconnect after send can also surface while
            # the one-shot socket is closing. Treat that as a missing optional
            # ack. Failures before send still raise.
            if ack_missing:
                return None
            _LOGGER.error(
                "TCX write failed for %s action %s: could not open command socket (%s)",
                frame.get("target"),
                frame.get("action"),
                type(exc).__name__,
            )
            raise AqualinkServiceException(
                "TCX write failed: could not open command socket"
            ) from exc

        if ack_missing or raw_ack is None:
            return None

        try:
            ack = json.loads(raw_ack)
        except (json.JSONDecodeError, TypeError) as exc:
            _LOGGER.error(
                "TCX write failed for %s action %s: cloud ack was not JSON",
                frame.get("target"),
                frame.get("action"),
            )
            raise AqualinkServiceException(
                "TCX write failed: cloud acknowledgement was not JSON"
            ) from exc

        if not isinstance(ack, dict):
            _LOGGER.error(
                "TCX write failed for %s action %s: cloud ack was not an object: %s",
                frame.get("target"),
                frame.get("action"),
                redact_value(ack),
            )
            raise AqualinkServiceException(
                "TCX write failed: cloud acknowledgement was not an object"
            )

        _LOGGER.debug("<- TCX WS ack: %s", redact_value(ack))
        return ack

    refresh_auth = getattr(client, "_refresh_auth", None)
    if refresh_auth is None:
        return await do_send()
    return await send_with_reauth_retry(do_send, refresh_auth)


def _ack_error_detail(ack: dict[str, Any]) -> str | None:
    """Return a human-readable error if the cloud ack is a failure frame."""
    service = ack.get("service")
    payload = ack.get("payload")
    if service in _ERROR_SERVICES:
        return _payload_error_text(payload) or str(service)

    if isinstance(payload, dict):
        for key in _ERROR_PAYLOAD_KEYS:
            value = payload.get(key)
            if value:
                # A success ack may include a "message" field; only treat
                # message as an error when the service already looks failed.
                if key == "message" and service not in _ERROR_SERVICES:
                    continue
                return str(value)
        status = payload.get("status")
        if isinstance(status, str) and status.lower() in _ERROR_STATUS_VALUES:
            return status

    error = ack.get("error")
    if error:
        return str(error)
    return None


def _payload_error_text(payload: Any) -> str | None:
    """Extract an error string from an ErrorStreamer payload."""
    if isinstance(payload, str) and payload:
        return payload
    if not isinstance(payload, dict):
        return None
    for key in _ERROR_PAYLOAD_KEYS:
        value = payload.get(key)
        if value:
            return str(value)
    return None
