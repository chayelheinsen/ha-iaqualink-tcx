"""Direct coordinator tests for SystemStatus handling."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from iaqualink.system import SystemStatus
import pytest

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailedUnreachable

from custom_components.iaqualink.coordinator import AqualinkDataUpdateCoordinator


def _coordinator(hass, system) -> AqualinkDataUpdateCoordinator:
    entry = MagicMock()
    entry.entry_id = "test-entry"
    return AqualinkDataUpdateCoordinator(hass, entry, system)


async def test_refresh_accepts_online_and_connected(hass) -> None:
    """ONLINE and CONNECTED are treated as reachable."""
    for status in (SystemStatus.ONLINE, SystemStatus.CONNECTED):
        system = MagicMock()
        system.NAME = "tcx"
        system.serial = "TCX00001"
        system.status = status
        system.refresh = AsyncMock()
        coordinator = _coordinator(hass, system)
        await coordinator._async_update_data()
        system.refresh.assert_awaited_once()


async def test_refresh_offline_raises_unreachable(hass) -> None:
    """OFFLINE after refresh raises UpdateFailedUnreachable."""
    system = MagicMock()
    system.NAME = "tcx"
    system.serial = "TCX00001"
    system.status = SystemStatus.OFFLINE
    system.refresh = AsyncMock()
    coordinator = _coordinator(hass, system)
    with pytest.raises(UpdateFailedUnreachable):
        await coordinator._async_update_data()


async def test_refresh_unauthorized_raises_auth_failed(hass) -> None:
    """Unauthorized refresh becomes ConfigEntryAuthFailed."""
    from iaqualink.exception import AqualinkServiceUnauthorizedException

    system = MagicMock()
    system.NAME = "tcx"
    system.serial = "TCX00001"
    system.refresh = AsyncMock(side_effect=AqualinkServiceUnauthorizedException)
    coordinator = _coordinator(hass, system)
    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()
