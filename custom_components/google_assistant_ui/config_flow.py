"""Config-Flow und Optionen für Google Assistant UI."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.google_assistant import const as ga
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    APPLIANCE_INTEGRATIONS,
    CONF_APPLIANCES,
    CONF_EXCLUDE_ENTITIES,
    CONF_EXPOSED_DOMAINS,
    CONF_INCLUDE_ENTITIES,
    CONF_PROJECT_ID,
    CONF_REPORT_STATE,
    CONF_SA_FILE,
    CONF_SA_JSON,
    CONF_SECURE_DEVICES_PIN,
    CONF_SEND_MATTER_IDS,
    DEFAULT_EXPOSED_DOMAINS,
    DEFAULT_REPORT_STATE,
    DEFAULT_SA_FILE,
    DEFAULT_SEND_MATTER_IDS,
    DOMAIN,
    SUPPORTED_DOMAINS,
    TITLE,
)
from .service_account import (
    ServiceAccountError,
    async_load_service_account,
    async_test_homegraph_login,
)


def _connection_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(
                CONF_PROJECT_ID, default=defaults.get(CONF_PROJECT_ID, "")
            ): selector.TextSelector(),
            vol.Optional(
                CONF_SA_FILE, default=defaults.get(CONF_SA_FILE, DEFAULT_SA_FILE)
            ): selector.TextSelector(),
            vol.Optional(CONF_SA_JSON, default=""): selector.TextSelector(
                selector.TextSelectorConfig(multiline=True)
            ),
        }
    )


class GoogleAssistantUiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Verbindung zu Google einrichten."""

    VERSION = 1

    async def _async_validate(
        self, user_input: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        """Service-Account laden, Anmeldung testen, Entry-Daten bauen."""
        errors: dict[str, str] = {}
        self._detail = ""
        try:
            sa = await async_load_service_account(self.hass, user_input)
            await async_test_homegraph_login(self.hass, sa)
        except ServiceAccountError as err:
            errors["base"] = err.key
            self._detail = err.detail
            return None, errors

        project_id = (user_input.get(CONF_PROJECT_ID) or "").strip() or sa.get(
            "project_id", ""
        )
        if not project_id:
            errors[CONF_PROJECT_ID] = "project_id_required"
            return None, errors

        data: dict[str, Any] = {CONF_PROJECT_ID: project_id}
        if (user_input.get(CONF_SA_JSON) or "").strip():
            data[CONF_SA_JSON] = user_input[CONF_SA_JSON].strip()
        else:
            data[CONF_SA_FILE] = user_input[CONF_SA_FILE].strip()
        return data, errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Projekt-ID und Service-Account abfragen."""
        if self.hass.data.get(ga.DATA_CONFIG) is not None:
            return self.async_abort(reason="yaml_active")
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._async_validate(user_input)
            if data is not None:
                return self.async_create_entry(
                    title=f"{TITLE} ({data[CONF_PROJECT_ID]})",
                    data=data,
                    options={
                        CONF_EXPOSED_DOMAINS: DEFAULT_EXPOSED_DOMAINS,
                        CONF_INCLUDE_ENTITIES: [],
                        CONF_EXCLUDE_ENTITIES: [],
                        CONF_REPORT_STATE: DEFAULT_REPORT_STATE,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _connection_schema({}), user_input or {}
            ),
            errors=errors,
            description_placeholders={
                "endpoint": ga.GOOGLE_ASSISTANT_API_ENDPOINT,
                "detail": getattr(self, "_detail", "") or "-",
            },
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Projekt-ID oder Service-Account ändern."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._async_validate(user_input)
            if data is not None:
                return self.async_update_reload_and_abort(
                    entry,
                    title=f"{TITLE} ({data[CONF_PROJECT_ID]})",
                    data=data,
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_connection_schema(dict(entry.data)),
            errors=errors,
            description_placeholders={"detail": getattr(self, "_detail", "") or "-"},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Optionen."""
        return GoogleAssistantUiOptionsFlow()


class GoogleAssistantUiOptionsFlow(OptionsFlow):
    """Was Google sehen und steuern darf."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Freigaben bearbeiten."""
        errors: dict[str, str] = {}
        if user_input is not None:
            pin = (user_input.get(CONF_SECURE_DEVICES_PIN) or "").strip()
            if pin and not pin.isdigit():
                errors[CONF_SECURE_DEVICES_PIN] = "pin_digits"
            overlap = set(user_input.get(CONF_INCLUDE_ENTITIES, [])) & set(
                user_input.get(CONF_EXCLUDE_ENTITIES, [])
            )
            if overlap:
                errors["base"] = "include_exclude_overlap"
            if not errors:
                user_input[CONF_SECURE_DEVICES_PIN] = pin
                return self.async_create_entry(data=user_input)

        opts = {**self.config_entry.options, **(user_input or {})}
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_EXPOSED_DOMAINS,
                    default=opts.get(CONF_EXPOSED_DOMAINS, DEFAULT_EXPOSED_DOMAINS),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=SUPPORTED_DOMAINS,
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="domains",
                        sort=True,
                    )
                ),
                vol.Optional(
                    CONF_INCLUDE_ENTITIES,
                    default=opts.get(CONF_INCLUDE_ENTITIES, []),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        multiple=True, domain=SUPPORTED_DOMAINS
                    )
                ),
                vol.Optional(
                    CONF_EXCLUDE_ENTITIES,
                    default=opts.get(CONF_EXCLUDE_ENTITIES, []),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        multiple=True, domain=SUPPORTED_DOMAINS
                    )
                ),
                vol.Optional(
                    CONF_APPLIANCES,
                    default=opts.get(CONF_APPLIANCES, []),
                ): selector.DeviceSelector(
                    selector.DeviceSelectorConfig(
                        multiple=True,
                        filter=[
                            selector.DeviceFilterSelectorConfig(integration=i)
                            for i in APPLIANCE_INTEGRATIONS
                        ],
                    )
                ),
                vol.Optional(
                    CONF_REPORT_STATE,
                    default=opts.get(CONF_REPORT_STATE, DEFAULT_REPORT_STATE),
                ): selector.BooleanSelector(),
                vol.Optional(
                    CONF_SEND_MATTER_IDS,
                    default=opts.get(CONF_SEND_MATTER_IDS, DEFAULT_SEND_MATTER_IDS),
                ): selector.BooleanSelector(),
                vol.Optional(
                    CONF_SECURE_DEVICES_PIN,
                    default=opts.get(CONF_SECURE_DEVICES_PIN, ""),
                ): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
