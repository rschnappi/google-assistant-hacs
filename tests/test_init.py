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


async def test_appliance(hass: HomeAssistant, hass_client) -> None:
    from homeassistant.helpers import device_registry as dr
    from pytest_homeassistant_custom_component.common import async_mock_service

    assert await async_setup_component(hass, "http", {})
    hc = MockConfigEntry(domain="homeconnect_ws")
    hc.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Küche")
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=hc.entry_id,
        identifiers={("homeconnect_ws", "1")},
        manufacturer="Bosch",
        model="Dishwasher",
        name="Bosch Dishwasher",
    )
    dr.async_get(hass).async_update_device(
        dev.id, name_by_user="Geschirrspüler Küche", area_id=area.id
    )
    reg = er.async_get(hass)

    def ent(domain, key, oid, state, attrs=None):
        reg.async_get_or_create(
            domain,
            "homeconnect_ws",
            f"1-{key}",
            device_id=dev.id,
            translation_key=key,
            suggested_object_id=oid,
            config_entry=hc,
        )
        hass.states.async_set(f"{domain}.{oid}", state, attrs or {})

    ent("switch", "switch_power_state", "gs_ein", "on")
    ent(
        "select",
        "select_program",
        "gs_prog",
        "dishcare_dishwasher_program_eco50",
        {
            "options": [
                "dishcare_dishwasher_program_eco50",
                "dishcare_dishwasher_program_kurz60",
            ]
        },
    )
    ent("sensor", "sensor_operation_state", "gs_state", "run")
    ent(
        "sensor",
        "sensor_remaining_program_time",
        "gs_rest",
        "0.5",
        {"unit_of_measurement": "h"},
    )
    ent(
        "sensor",
        "sensor_active_program",
        "gs_aktiv",
        "dishcare_dishwasher_program_eco50",
    )
    ent("button", "button_start_program", "gs_start", "unknown")
    ent("button", "button_abort_program", "gs_stop", "unknown")
    ent("binary_sensor", "binary_remote_start_allowed", "gs_fern", "off")

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={"project_id": "proj-1", "service_account_json": json.dumps(SA)},
        options={
            "exposed_domains": ["switch", "select"],
            "report_state": False,
            "appliances": [dev.id],
        },
    )
    entry.add_to_hass(hass)
    with patch(
        "homeassistant.components.google_assistant.helpers.AbstractConfig.async_sync_entities_all",
        return_value=204,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    client = await hass_client()
    gid = f"appliance.{dev.id}"

    body = await (
        await client.post(
            "/api/google_assistant",
            json={"requestId": "s", "inputs": [{"intent": "action.devices.SYNC"}]},
        )
    ).json()
    ids = [d["id"] for d in body["payload"]["devices"]]
    assert ids == [gid], ids  # Einzelteile nicht doppelt
    d = body["payload"]["devices"][0]
    assert d["type"] == "action.devices.types.DISHWASHER"
    assert d["roomHint"] == "Küche"
    assert "action.devices.traits.Modes" in d["traits"]
    assert d["attributes"]["pausable"] is False
    assert len(d["attributes"]["availableModes"][0]["settings"]) == 2

    body = await (
        await client.post(
            "/api/google_assistant",
            json={
                "requestId": "q",
                "inputs": [
                    {
                        "intent": "action.devices.QUERY",
                        "payload": {"devices": [{"id": gid}]},
                    }
                ],
            },
        )
    ).json()
    st = body["payload"]["devices"][gid]
    assert st["on"] is True and st["isRunning"] is True
    assert st["currentTotalRemainingTime"] == 1800
    assert st["currentModeSettings"] == {"program": "dishcare_dishwasher_program_eco50"}

    presses = async_mock_service(hass, "button", "press")
    selects = async_mock_service(hass, "select", "select_option")
    body = await (
        await client.post(
            "/api/google_assistant",
            json={
                "requestId": "e",
                "inputs": [
                    {
                        "intent": "action.devices.EXECUTE",
                        "payload": {
                            "commands": [
                                {
                                    "devices": [{"id": gid}],
                                    "execution": [
                                        {
                                            "command": "action.devices.commands.StartStop",
                                            "params": {"start": True},
                                        }
                                    ],
                                },
                                {
                                    "devices": [{"id": gid}],
                                    "execution": [
                                        {
                                            "command": "action.devices.commands.SetModes",
                                            "params": {
                                                "updateModeSettings": {
                                                    "program": "dishcare_dishwasher_program_kurz60"
                                                }
                                            },
                                        }
                                    ],
                                },
                                {
                                    "devices": [{"id": gid}],
                                    "execution": [
                                        {
                                            "command": "action.devices.commands.StartStop",
                                            "params": {"start": False},
                                        }
                                    ],
                                },
                            ]
                        },
                    }
                ],
            },
        )
    ).json()
    cmds = body["payload"]["commands"]
    assert cmds[0]["status"] == "ERROR" and cmds[0]["errorCode"] == "remoteSetDisabled"
    assert cmds[1]["status"] == "SUCCESS"
    assert selects[0].data["option"] == "dishcare_dishwasher_program_kurz60"
    assert cmds[2]["status"] == "SUCCESS"
    assert presses[0].data["entity_id"] == "button.gs_stop"

    # Report State: Zustandsänderung → Meldung an Google
    from datetime import timedelta
    from unittest.mock import AsyncMock
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed
    from custom_components.google_assistant_ui.appliances import (
        async_setup_report_state,
    )

    cfg = entry.runtime_data
    cfg.async_get_agent_users = lambda: {"agent": {}}
    cfg.async_report_state_all = AsyncMock()
    cancel = async_setup_report_state(hass, cfg, [dev.id])
    hass.states.async_set("sensor.gs_state", "pause")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=3))
    await hass.async_block_till_done()
    msg = cfg.async_report_state_all.call_args[0][0]
    assert msg["devices"]["states"][gid]["isPaused"] is True
    cancel()
