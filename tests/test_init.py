"""Tests für Google Assistant UI."""

import json
from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.google_assistant_ui.const import DOMAIN

SA = {
    "private_key": "x",
    "client_email": "a@b.iam.gserviceaccount.com",
    "project_id": "proj-1",
}


async def test_flow_file(hass: HomeAssistant, tmp_path) -> None:
    (tmp_path_cfg := hass.config.config_dir)
    with open(f"{tmp_path_cfg}/SERVICE_ACCOUNT.json", "w") as f:
        json.dump(SA, f)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == "form"
    with (
        patch(
            "custom_components.google_assistant_ui.config_flow.async_test_homegraph_login"
        ),
        patch(
            "custom_components.google_assistant_ui.async_setup_entry", return_value=True
        ),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"service_account_file": "SERVICE_ACCOUNT.json"}
        )
    assert result["type"] == "create_entry", result
    assert result["data"] == {
        "project_id": "proj-1",
        "service_account_file": "SERVICE_ACCOUNT.json",
    }


async def test_flow_errors(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"service_account_file": "fehlt.json"}
    )
    assert result["errors"] == {"base": "sa_file_not_found"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"service_account_json": "{kaputt"}
    )
    assert result["errors"] == {"base": "sa_invalid_json"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"service_account_file": "../etc/passwd"}
    )
    assert result["errors"] == {"base": "sa_file_outside_config"}


async def test_setup_expose_and_sync(hass: HomeAssistant, hass_client) -> None:
    assert await async_setup_component(hass, "http", {})
    area = ar.async_get(hass).async_create("Küche")
    reg = er.async_get(hass)
    reg.async_get_or_create("light", "test", "l1", suggested_object_id="kuche")
    reg.async_update_entity("light.kuche", area_id=area.id)
    hass.states.async_set(
        "light.kuche",
        "on",
        {
            "friendly_name": "Licht Küche",
            "supported_color_modes": ["onoff"],
            "color_mode": "onoff",
        },
    )
    hass.states.async_set("switch.firewall", "on", {"friendly_name": "Firewall"})
    hass.states.async_set("switch.christbaum", "off", {"friendly_name": "Christbaum"})
    hass.states.async_set(
        "light.ofen",
        "off",
        {"friendly_name": "Ofen", "supported_color_modes": ["onoff"]},
    )

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={"project_id": "proj-1", "service_account_json": json.dumps(SA)},
        options={
            "exposed_domains": ["light"],
            "include_entities": ["switch.christbaum"],
            "exclude_entities": ["light.ofen"],
            "report_state": False,
        },
    )
    entry.add_to_hass(hass)
    with patch(
        "homeassistant.components.google_assistant.helpers.AbstractConfig.async_sync_entities_all",
        return_value=204,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is config_entries.ConfigEntryState.LOADED

    def exposed(eid):
        # Signatur ändert sich je nach HA-Version (State bzw. entity_id)
        try:
            return entry.runtime_data.should_expose(hass.states.get(eid))
        except AttributeError:
            return entry.runtime_data.should_expose(eid)

    assert exposed("light.kuche")
    assert exposed("switch.christbaum")
    assert not exposed("switch.firewall")
    assert not exposed("light.ofen")

    client = await hass_client()
    resp = await client.post(
        "/api/google_assistant",
        json={"requestId": "r1", "inputs": [{"intent": "action.devices.SYNC"}]},
    )
    assert resp.status == 200
    body = await resp.json()
    ids = sorted(d["id"] for d in body["payload"]["devices"])
    assert ids == ["light.kuche", "switch.christbaum"], body
    kuche = next(d for d in body["payload"]["devices"] if d["id"] == "light.kuche")
    assert kuche.get("roomHint") == "Küche"

    assert hass.states.get("button.google_assistant_sync_with_google") is not None

    # Optionen ändern → Reload, Endpunkt bleibt
    with patch(
        "homeassistant.components.google_assistant.helpers.AbstractConfig.async_sync_entities_all",
        return_value=204,
    ):
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "exposed_domains": ["light", "switch"]}
        )
        await hass.async_block_till_done()
    assert exposed("switch.firewall")
    resp = await client.post(
        "/api/google_assistant",
        json={"requestId": "r2", "inputs": [{"intent": "action.devices.SYNC"}]},
    )
    assert resp.status == 200

    assert await hass.config_entries.async_unload(entry.entry_id)
    resp = await client.post(
        "/api/google_assistant", json={"requestId": "r3", "inputs": []}
    )
    assert resp.status == 503


async def test_flow_bom_and_garbage(hass: HomeAssistant) -> None:
    with open(f"{hass.config.config_dir}/SA.json", "w", encoding="utf-8-sig") as f:
        f.write("\n  " + json.dumps(SA, indent=2) + "\n\n")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with (
        patch(
            "custom_components.google_assistant_ui.config_flow.async_test_homegraph_login"
        ),
        patch(
            "custom_components.google_assistant_ui.async_setup_entry", return_value=True
        ),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"service_account_file": "SA.json"}
        )
    assert result["type"] == "create_entry", result


def test_strip_matter_ids() -> None:
    from custom_components.google_assistant_ui import strip_matter_ids

    res = {
        "requestId": "1",
        "payload": {
            "devices": [
                {
                    "id": "light.a",
                    "matterUniqueId": "x",
                    "matterOriginalVendorId": "0x1",
                    "matterOriginalProductId": "0x2",
                    "name": {"name": "A"},
                },
                {"id": "light.b"},
            ]
        },
    }
    strip_matter_ids(res)
    assert res["payload"]["devices"][0] == {"id": "light.a", "name": {"name": "A"}}
    strip_matter_ids({"payload": {}})
    strip_matter_ids(None)
