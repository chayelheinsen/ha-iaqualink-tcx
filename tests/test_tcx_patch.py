"""Tests for the iaqualink 0.8.0 TCX write-frame patch."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from iaqualink.client import AqualinkClient
from iaqualink.exception import AqualinkServiceException
from iaqualink.systems.tcx.system import TcxSystem
from iaqualink.systems.tcx.ws import TcxStateSubscription
from iaqualink.utils.websockets import client_token
import pytest

from custom_components.iaqualink.tcx_patch import apply_tcx_write_patch

from .conftest import make_tcx_system


def _ws_cm(ws: AsyncMock) -> MagicMock:
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=ws)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm


def _success_ack() -> str:
    return json.dumps(
        {
            "service": "StateController",
            "target": "TCX00001",
            "payload": {"ok": True},
        }
    )


def _attach_ws(
    system: TcxSystem,
    *,
    ack: str | None = None,
    receive_error: BaseException | None = None,
) -> AsyncMock:
    ws = AsyncMock()
    ws.send_text = AsyncMock()
    if receive_error is not None:
        ws.receive_text = AsyncMock(side_effect=receive_error)
    else:
        ws.receive_text = AsyncMock(return_value=ack if ack is not None else _success_ack())
    system.aqualink.ws_connect = MagicMock(return_value=_ws_cm(ws))
    system.aqualink.user_id = "user-1"
    system.aqualink.authentication_token = "auth-token"
    system.aqualink.app_client_id = "app-client"
    return ws


def _sent_frame(ws: AsyncMock) -> dict[str, Any]:
    ws.send_text.assert_awaited()
    raw = ws.send_text.await_args.args[0]
    return json.loads(raw)


@pytest.fixture(autouse=True)
def _apply_patch() -> None:
    apply_tcx_write_patch()


async def test_set_filter_pump_wraps_desired_state(client: AqualinkClient) -> None:
    """Filter-pump writes send payload.state.desired plus clientToken."""
    system = make_tcx_system(client)
    ws = _attach_ws(system)

    await system.set_filter_pump(1)

    frame = _sent_frame(ws)
    assert frame["service"] == "StateController"
    assert frame["namespace"] == "filtration"
    assert frame["action"] == "setFilterPumpState"
    assert frame["target"] == system.serial
    assert frame["payload"] == {
        "state": {"desired": {"pool": {"st": 1}}},
        "clientToken": client_token(system.aqualink),
    }


async def test_set_vsp_min_speed_wraps_desired_state(client: AqualinkClient) -> None:
    """VSP min-speed writes send payload.state.desired plus clientToken."""
    system = make_tcx_system(client)
    ws = _attach_ws(system)

    await system.set_vsp_min_speed(1050)

    frame = _sent_frame(ws)
    assert frame["namespace"] == "vsp"
    assert frame["action"] == "setMinMasterSpeed"
    assert frame["payload"] == {
        "state": {"desired": {"ecm0": {"minSpd": 1050}}},
        "clientToken": client_token(system.aqualink),
    }


async def test_missing_ack_logs_and_raises(
    client: AqualinkClient, caplog: pytest.LogCaptureFixture
) -> None:
    """A timeout waiting for the cloud ack is logged and raised."""
    system = make_tcx_system(client)
    _attach_ws(system, receive_error=TimeoutError())

    with pytest.raises(AqualinkServiceException, match="no cloud acknowledgement"):
        await system.set_filter_pump(0)

    assert "no cloud ack" in caplog.text
    assert "setFilterPumpState" in caplog.text


async def test_cloud_error_frame_logs_and_raises(
    client: AqualinkClient, caplog: pytest.LogCaptureFixture
) -> None:
    """An ErrorStreamer ack is logged and raised instead of succeeding."""
    system = make_tcx_system(client)
    _attach_ws(
        system,
        ack=json.dumps(
            {
                "service": "ErrorStreamer",
                "target": system.serial,
                "payload": {"message": "invalid desired state"},
            }
        ),
    )

    with pytest.raises(AqualinkServiceException, match="invalid desired state"):
        await system.set_vsp_min_speed(900)

    assert "cloud error frame" in caplog.text
    assert "invalid desired state" in caplog.text


def test_patch_application_is_idempotent() -> None:
    """Reloading the config entry must not wrap the patch a second time."""
    apply_tcx_write_patch()
    first = TcxStateSubscription._send_command_frame
    apply_tcx_write_patch()
    apply_tcx_write_patch()

    assert TcxStateSubscription._send_command_frame is first
    assert TcxSystem._send_command_frame is first
    assert getattr(first, "_ha_iaqualink_tcx_write_patch", False) is True
