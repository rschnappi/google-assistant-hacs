"""Google Assistant UI – manuelles Google Assistant ohne YAML und ohne Abo.

Nutzt den Code der eingebauten Integration ``google_assistant`` (Sync, Query,
Execute, Report State, Local SDK), konfiguriert ihn aber komplett über die
Oberfläche: Verbindung per Config-Flow, Freigaben per Optionen.
"""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any

from aiohttp.web import Request, Response
from homeassistant.components.google_assistant import const as ga
from homeassistant.components.google_assistant.http import GoogleConfig
from homeassistant.components.google_assistant.smart_home import async_handle_message
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .appliances import (
    async_build_appliances,
    async_handle,
    async_setup_report_state,
)
from .const import (
    CONF_APPLIANCES,
    CONF_EXCLUDE_ENTITIES,
    CONF_EXPOSED_DOMAINS,
    CONF_INCLUDE_ENTITIES,
    CONF_PROJECT_ID,
    CONF_REPORT_STATE,
    CONF_SECURE_DEVICES_PIN,
    CONF_SEND_MATTER_IDS,
    DEFAULT_EXPOSED_DOMAINS,
    DEFAULT_REPORT_STATE,
    DEFAULT_SEND_MATTER_IDS,
    DOMAIN,
    MATTER_KEYS,
    SERVICE_REQUEST_SYNC,
)
from .service_account import ServiceAccountError, async_load_service_account

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

DATA_VIEW = f"{DOMAIN}_view"

type GaUiConfigEntry = ConfigEntry[GoogleConfig]


def build_google_config(
    entry: ConfigEntry, service_account: dict[str, Any]
) -> dict[str, Any]:
    """Config-Dict im Format der eingebauten Integration aus Entry + Optionen."""
    opts = entry.options
    entity_config: dict[str, dict[str, Any]] = {}
    for entity_id in opts.get(CONF_EXCLUDE_ENTITIES, []):
        entity_config[entity_id] = {ga.CONF_EXPOSE: False}
    for entity_id in opts.get(CONF_INCLUDE_ENTITIES, []):
        entity_config[entity_id] = {ga.CONF_EXPOSE: True}

    config: dict[str, Any] = {
        ga.CONF_PROJECT_ID: entry.data[CONF_PROJECT_ID],
        ga.CONF_SERVICE_ACCOUNT: {
            ga.CONF_PRIVATE_KEY: service_account["private_key"],
            ga.CONF_CLIENT_EMAIL: service_account["client_email"],
        },
        ga.CONF_REPORT_STATE: opts.get(CONF_REPORT_STATE, DEFAULT_REPORT_STATE),
        ga.CONF_EXPOSE_BY_DEFAULT: True,
        ga.CONF_EXPOSED_DOMAINS: list(
            opts.get(CONF_EXPOSED_DOMAINS, DEFAULT_EXPOSED_DOMAINS)
        ),
        ga.CONF_ENTITY_CONFIG: entity_config,
    }
    if pin := (opts.get(CONF_SECURE_DEVICES_PIN) or "").strip():
        config[ga.CONF_SECURE_DEVICES_PIN] = pin
    return config


class GoogleAssistantUiView(HomeAssistantView):
    """Fulfillment-Endpunkt /api/google_assistant.

    Wird einmal registriert (aiohttp kann Routen nicht entfernen) und leitet an
    die gerade aktive Konfiguration weiter.
    """

    url = ga.GOOGLE_ASSISTANT_API_ENDPOINT
    name = "api:google_assistant_ui"
    requires_auth = True

    async def post(self, request: Request) -> Response:
        """Anfrage von Google verarbeiten."""
        hass: HomeAssistant = request.app[KEY_HASS]
        google_config: GoogleConfig | None = hass.data.get(DOMAIN)
        if google_config is None:
            return self.json_message(
                "Google Assistant UI ist nicht aktiv", HTTPStatus.SERVICE_UNAVAILABLE
            )
        message: dict = await request.json()
        user_id = request["hass_user"].id

        async def core(msg: dict) -> dict:
            return await async_handle_message(
                hass, google_config, user_id, user_id, msg, ga.SOURCE_CLOUD
            )

        core.report_state = bool(google_config.should_report_state)

        device_ids = getattr(google_config, "appliance_ids", [])
        if device_ids:
            intent = ((message.get("inputs") or [{}])[0] or {}).get("intent")
            cache = getattr(google_config, "appliances", None)
            if cache is None or intent == "action.devices.SYNC":
                cache = await async_build_appliances(hass, device_ids)
                google_config.appliances = cache
            result = await async_handle(hass, cache, message, core)
        else:
            result = await core(message)
        if not getattr(google_config, "send_matter_ids", DEFAULT_SEND_MATTER_IDS):
            strip_matter_ids(result)
        return self.json(result)


def strip_matter_ids(result: Any) -> None:
    """Matter-Kennungen aus einer SYNC-Antwort entfernen."""
    if not isinstance(result, dict):
        return
    devices = (result.get("payload") or {}).get("devices")
    if not isinstance(devices, list):
        return
    for device in devices:
        if isinstance(device, dict):
            for key in MATTER_KEYS:
                device.pop(key, None)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienst registrieren."""

    async def _request_sync(call: ServiceCall) -> None:
        google_config: GoogleConfig | None = hass.data.get(DOMAIN)
        if google_config is None:
            return
        await google_config.async_sync_entities_all()

    hass.services.async_register(DOMAIN, SERVICE_REQUEST_SYNC, _request_sync)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GaUiConfigEntry) -> bool:
    """Integration starten."""
    if hass.data.get(ga.DATA_CONFIG) is not None:
        # YAML-Block google_assistant: belegt denselben Endpunkt
        raise ConfigEntryError(translation_domain=DOMAIN, translation_key="yaml_active")

    try:
        service_account = await async_load_service_account(hass, dict(entry.data))
    except ServiceAccountError as err:
        if err.key == "sa_file_not_found":
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN, translation_key="sa_file_not_found"
            ) from err
        raise ConfigEntryError(
            translation_domain=DOMAIN, translation_key=err.key
        ) from err

    config = build_google_config(entry, service_account)
    appliance_ids = list(entry.options.get(CONF_APPLIANCES, []))
    if appliance_ids:
        # Einzelteile der Hausgeräte nicht zusätzlich an Google geben
        ent_reg = er.async_get(hass)
        for device_id in appliance_ids:
            for e in er.async_entries_for_device(ent_reg, device_id):
                config[ga.CONF_ENTITY_CONFIG][e.entity_id] = {ga.CONF_EXPOSE: False}
    google_config = GoogleConfig(hass, config)
    google_config.appliance_ids = appliance_ids
    google_config.appliances = None
    google_config.send_matter_ids = entry.options.get(
        CONF_SEND_MATTER_IDS, DEFAULT_SEND_MATTER_IDS
    )
    await google_config.async_initialize()

    entry.runtime_data = google_config
    hass.data[DOMAIN] = google_config

    if not hass.data.get(DATA_VIEW):
        hass.http.register_view(GoogleAssistantUiView())
        hass.data[DATA_VIEW] = True

    if hasattr(google_config, "async_update_report_state"):
        google_config.async_update_report_state()
    elif google_config.should_report_state:
        google_config.async_enable_report_state()

    if appliance_ids and google_config.should_report_state:
        google_config.appliances = await async_build_appliances(hass, appliance_ids)
        entry.async_on_unload(
            async_setup_report_state(hass, google_config, appliance_ids)
        )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: GaUiConfigEntry) -> None:
    """Freigaben geändert → neu laden; der Start synchronisiert mit Google."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GaUiConfigEntry) -> bool:
    """Integration entladen."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        google_config = entry.runtime_data
        google_config.async_disable_report_state()
        google_config.async_disable_local_sdk()
        google_config.async_deinitialize()
        hass.data.pop(DOMAIN, None)
    return unloaded
