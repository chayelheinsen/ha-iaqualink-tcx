"""Support for Aqualink button entities."""

from typing import override

from iaqualink.device import AqualinkButton

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import AqualinkConfigEntry, refresh_system
from .entity import AqualinkEntity
from .utils import await_or_reraise

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: AqualinkConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up discovered button entities."""
    async_add_entities(
        HassAqualinkButton(
            config_entry.runtime_data.coordinators[dev.system.serial], dev
        )
        for dev in config_entry.runtime_data.buttons
    )


class HassAqualinkButton(AqualinkEntity[AqualinkButton], ButtonEntity):
    """Representation of a button entity."""

    @refresh_system
    @override
    async def async_press(self) -> None:
        """Press the button."""
        await await_or_reraise(
            self.hass, self.coordinator.config_entry, self.dev.press()
        )
