"""Knopf „Mit Google synchronisieren“."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GaUiConfigEntry
from .const import CONF_PROJECT_ID, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GaUiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Knopf anlegen."""
    async_add_entities([SyncButton(entry)])


class SyncButton(ButtonEntity):
    """Freigegebene Geräte sofort an Google melden."""

    _attr_has_entity_name = True
    _attr_translation_key = "sync_devices"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry: GaUiConfigEntry) -> None:
        """Initialisieren."""
        self._entry = entry
        project_id = entry.data[CONF_PROJECT_ID]
        self._attr_unique_id = f"{project_id}_sync"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, project_id)},
            name="Google Assistant",
            manufacturer="Google",
            model=f"Projekt {project_id}",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_press(self) -> None:
        """Sync anstoßen."""
        result = await self._entry.runtime_data.async_sync_entities_all()
        if result == 204:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_linked"
            )
        if result != 200:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sync_failed",
                translation_placeholders={"code": str(result)},
            )
