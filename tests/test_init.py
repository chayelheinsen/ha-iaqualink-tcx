"""Integration setup, coordinator, and TCX entity tests."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from iaqualink.client import AqualinkClient
from iaqualink.system import SystemStatus, UnsupportedSystem
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from homeassistant.components.climate import DOMAIN as CLIMATE_DOMAIN
from homeassistant.components.fan import DOMAIN as FAN_DOMAIN
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .conftest import (
    PATCH_PREFIX,
    build_tcx_devices,
    make_tcx_system,
    make_unsupported_system,
    setup_tcx_entry,
)


def _entity_ids_for_domain(
    hass: HomeAssistant, config_entry: MockConfigEntry, domain: str
) -> list[str]:
    registry = er.async_get(hass)
    return [
        entry.entity_id
        for entry in er.async_entries_for_config_entry(registry, config_entry.entry_id)
        if entry.domain == domain
    ]


async def test_setup_creates_tcx_entities(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    client: AqualinkClient,
) -> None:
    """TCX setup creates pump, fan, sensors, numbers, climate, aux, and lights."""
    system = make_tcx_system(client)
    await setup_tcx_entry(hass, config_entry, system)

    assert config_entry.state is ConfigEntryState.LOADED

    switch_ids = _entity_ids_for_domain(hass, config_entry, SWITCH_DOMAIN)
    fan_ids = _entity_ids_for_domain(hass, config_entry, FAN_DOMAIN)
    sensor_ids = _entity_ids_for_domain(hass, config_entry, SENSOR_DOMAIN)
    number_ids = _entity_ids_for_domain(hass, config_entry, NUMBER_DOMAIN)
    climate_ids = _entity_ids_for_domain(hass, config_entry, CLIMATE_DOMAIN)
    light_ids = _entity_ids_for_domain(hass, config_entry, LIGHT_DOMAIN)

    assert any("filter_pump" in entity_id for entity_id in switch_ids)
    assert any("spa" in entity_id for entity_id in switch_ids)
    assert fan_ids
    assert any("water_temperature" in entity_id for entity_id in sensor_ids)
    assert any("air_temperature" in entity_id for entity_id in sensor_ids)
    assert number_ids
    assert climate_ids
    assert light_ids

    filter_pump = next(entity_id for entity_id in switch_ids if "filter_pump" in entity_id)
    assert hass.states.get(filter_pump).state == STATE_ON

    fan_state = hass.states.get(fan_ids[0])
    assert fan_state is not None
    assert fan_state.state == STATE_ON
    assert fan_state.attributes.get("preset_modes") == ["Low", "High"]

    climate_state = hass.states.get(climate_ids[0])
    assert climate_state is not None
    assert climate_state.state == "heat"
    assert climate_state.attributes.get("temperature") is not None


async def test_coordinator_refresh_uses_system_refresh(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    client: AqualinkClient,
) -> None:
    """Coordinator refresh calls iaqualink 0.8.0 system.refresh()."""
    system = make_tcx_system(client)
    await setup_tcx_entry(hass, config_entry, system)

    system.refresh.reset_mock()
    coordinator = config_entry.runtime_data.coordinators[system.serial]
    await coordinator.async_refresh()
    system.refresh.assert_awaited()


async def test_coordinator_offline_marks_entities_unavailable(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    client: AqualinkClient,
    freezer,
) -> None:
    """SystemStatus other than ONLINE/CONNECTED marks entities unavailable."""
    system = make_tcx_system(client)
    await setup_tcx_entry(hass, config_entry, system)

    switch_ids = _entity_ids_for_domain(hass, config_entry, SWITCH_DOMAIN)
    filter_pump = next(entity_id for entity_id in switch_ids if "filter_pump" in entity_id)
    assert hass.states.get(filter_pump).state == STATE_ON

    async def _offline() -> None:
        system.status = SystemStatus.OFFLINE

    system.refresh = AsyncMock(side_effect=_offline)
    freezer.tick(30)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(filter_pump).state == STATE_UNAVAILABLE


async def test_unsupported_system_is_skipped(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    client: AqualinkClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """UnsupportedSystem entries are skipped and setup still loads."""
    system = make_unsupported_system(client)
    config_entry.add_to_hass(hass)

    with (
        patch(f"{PATCH_PREFIX}.AqualinkClient.login", return_value=None),
        patch(
            f"{PATCH_PREFIX}.AqualinkClient.get_systems",
            return_value={system.serial: system},
        ),
        patch(f"{PATCH_PREFIX}.AqualinkClient.close", return_value=None),
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert "Unsupported system type" in caplog.text
    assert isinstance(system, UnsupportedSystem)
    assert system.supported is False


async def test_unsupported_system_does_not_block_tcx(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    client: AqualinkClient,
) -> None:
    """A TCX system still loads when the account also has an unsupported system."""
    tcx = make_tcx_system(client)
    unsupported = make_unsupported_system(client)
    devices = build_tcx_devices(tcx)

    async def _refresh() -> None:
        tcx.status = SystemStatus.ONLINE

    tcx.refresh = AsyncMock(side_effect=_refresh)
    tcx.get_devices = AsyncMock(return_value=devices)
    config_entry.add_to_hass(hass)

    with (
        patch(f"{PATCH_PREFIX}.AqualinkClient.login", return_value=None),
        patch(
            f"{PATCH_PREFIX}.AqualinkClient.get_systems",
            return_value={tcx.serial: tcx, unsupported.serial: unsupported},
        ),
        patch(f"{PATCH_PREFIX}.AqualinkClient.close", return_value=None),
    ):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert tcx.serial in config_entry.runtime_data.coordinators
    assert unsupported.serial not in config_entry.runtime_data.coordinators
    assert _entity_ids_for_domain(hass, config_entry, FAN_DOMAIN)
