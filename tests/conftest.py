"""Shared fixtures for iAquaLink TCX tests."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from iaqualink.client import AqualinkClient
from iaqualink.system import SystemStatus, UnsupportedSystem
from iaqualink.systems.tcx.device import TcxDevice
from iaqualink.systems.tcx.enums import LightType, WaterStatus
from iaqualink.systems.tcx.system import TcxSystem
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

DOMAIN = "iaqualink"
MOCK_USERNAME = "test@example.com"
MOCK_PASSWORD = "password"
MOCK_DATA = {CONF_USERNAME: MOCK_USERNAME, CONF_PASSWORD: MOCK_PASSWORD}
PATCH_PREFIX = "custom_components.iaqualink"


@pytest.fixture(name="client")
def client_fixture() -> AqualinkClient:
    """Return an iAquaLink client."""
    return AqualinkClient(username=MOCK_USERNAME, password=MOCK_PASSWORD)


@pytest.fixture(name="config_entry")
def config_entry_fixture() -> MockConfigEntry:
    """Return a mock iAquaLink config entry."""
    return MockConfigEntry(domain=DOMAIN, data=MOCK_DATA)


def make_tcx_system(client: AqualinkClient) -> TcxSystem:
    """Create a TCX system with a stable serial and name."""
    system = TcxSystem(
        aqualink=client,
        data={
            "name": "Pool",
            "serial_number": "TCX00001",
            "device_type": "tcx",
        },
    )
    system.status = SystemStatus.ONLINE
    system.temp_unit = "F"
    return system


def make_unsupported_system(client: AqualinkClient) -> UnsupportedSystem:
    """Create an unsupported system object."""
    system = UnsupportedSystem(
        aqualink=client,
        data={
            "name": "Unknown",
            "serial_number": "UNK00001",
            "device_type": "foo",
        },
    )
    return system


def tcx_device(system: TcxSystem, data: dict) -> TcxDevice:
    """Create a TCX device from wire-like data."""
    return TcxDevice.from_data(system, data)


def build_tcx_devices(system: TcxSystem) -> dict[str, TcxDevice]:
    """Build a representative TCX device set for entity creation tests."""
    devices = {
        "filt0": tcx_device(
            system, {"name": "filt0", "st": 1, "fr": "Filter Pump"}
        ),
        "ecm0": tcx_device(
            system,
            {
                "name": "ecm0",
                "st": 1,
                "fr": "Variable Speed Pump",
                "cmdSpd": 2400,
                "minSpd": 600,
                "maxSpd": 3450,
                "spdList": [
                    {"name": "Low", "speed": 1200},
                    {"name": "High", "speed": 2750},
                ],
            },
        ),
        "ecm0_minSpd": tcx_device(
            system,
            {
                "name": "ecm0_minSpd",
                "minSpd": 600,
                "maxSpd": 3450,
            },
        ),
        "water": tcx_device(
            system,
            {
                "name": "water",
                "fr": "Water Temperature",
                "us": WaterStatus.VALID,
                "value": 820,
            },
        ),
        "air": tcx_device(
            system,
            {"name": "air", "fr": "Air Temperature", "us": 1, "value": 710},
        ),
        "TspBdy0": tcx_device(
            system,
            {
                "name": "TspBdy0",
                "bodyName": "Heater",
                "heatEnabled": 1,
                "waterTempSet": 840,
            },
        ),
        "TspBdy0_water": tcx_device(
            system,
            {"name": "TspBdy0_water", "waterTempSet": 840},
        ),
        "aux1": tcx_device(
            system, {"name": "aux1", "st": 0, "fr": "Spa"}
        ),
        "aux2": tcx_device(
            system,
            {
                "name": "aux2",
                "st": 1,
                "fr": "Pool Light",
                "et": LightType.JANDY_WATERCOLORS,
                "currClr": 2,
                "statClr": 4,
            },
        ),
    }
    system.devices = devices
    return devices


async def setup_tcx_entry(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    system: TcxSystem,
    devices: dict[str, TcxDevice] | None = None,
) -> None:
    """Set up a config entry with a mocked TCX system."""
    if devices is None:
        devices = build_tcx_devices(system)

    async def _refresh() -> None:
        system.status = SystemStatus.ONLINE

    system.refresh = AsyncMock(side_effect=_refresh)
    system.get_devices = AsyncMock(return_value=devices)
    config_entry.add_to_hass(hass)

    with (
        patch(f"{PATCH_PREFIX}.AqualinkClient.login", return_value=None),
        patch(
            f"{PATCH_PREFIX}.AqualinkClient.get_systems",
            return_value={system.serial: system},
        ),
        patch(f"{PATCH_PREFIX}.AqualinkClient.close", return_value=None),
    ):
        assert await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
