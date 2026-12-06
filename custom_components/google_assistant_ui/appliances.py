"""Hausgeräte als echte Google-Geräte (Waschmaschine, Geschirrspüler, Backofen, …).

Home Assistant zerlegt ein Hausgerät in Schalter, Auswahl, Sensoren und Tasten.
Die eingebaute Google-Anbindung kennt nur diese Einzelteile – Google sieht dann
nur einen Schalter. Hier werden die Teile eines Geräts zu einem Google-Gerät
zusammengefasst, mit den Traits OnOff, StartStop, RunCycle und Modes (Programm).

Unterstützt werden Geräte, deren Entitäten die üblichen Übersetzungsschlüssel
der Home-Connect-Integrationen tragen (homeconnect_ws, home_connect).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any

from homeassistant.const import ATTR_ENTITY_ID, ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.translation import async_get_translations

_LOGGER = logging.getLogger(__name__)

ID_PREFIX = "appliance."

PREFIX_TYPES = "action.devices.types."
PREFIX_TRAITS = "action.devices.traits."
PREFIX_COMMANDS = "action.devices.commands."

# Gerätemodell (Home Connect) → Google-Gerätetyp und Standardname
MODEL_TYPES: dict[str, tuple[str, dict[str, str]]] = {
    "dishwasher": ("DISHWASHER", {"de": "Geschirrspüler", "en": "Dishwasher"}),
    "washer": ("WASHER", {"de": "Waschmaschine", "en": "Washer"}),
    "washerdryer": ("WASHER", {"de": "Waschmaschine", "en": "Washer"}),
    "dryer": ("DRYER", {"de": "Trockner", "en": "Dryer"}),
    "oven": ("OVEN", {"de": "Backofen", "en": "Oven"}),
    "coffeemaker": ("COFFEE_MAKER", {"de": "Kaffeemaschine", "en": "Coffee maker"}),
    "hood": ("HOOD", {"de": "Dunstabzug", "en": "Hood"}),
}

# Rolle → Übersetzungsschlüssel der Entität (erste passende gewinnt)
ROLE_KEYS: dict[str, tuple[str, ...]] = {
    "power": ("switch_power_state", "power"),
    "program": ("select_program", "selected_program"),
    "active_program": ("sensor_active_program", "active_program"),
    "state": ("sensor_operation_state", "operation_state"),
    "remaining": ("sensor_remaining_program_time", "program_remaining_time"),
    "progress": ("sensor_program_progress", "program_progress"),
    "phase": ("sensor_program_phase", "sensor_process_phase"),
    "start": ("button_start_program", "start_program"),
    "stop": ("button_abort_program", "stop_program", "abort_program"),
    "pause": ("button_pause_program", "pause_program"),
    "resume": ("button_resume_program", "resume_program"),
    "remote_start": ("binary_remote_start_allowed", "remote_start"),
}

RUNNING_STATES = {"run", "delayedstart", "pause", "actionrequired", "aborting"}
OFFLINE = {"unavailable", "unknown", None}
UNIT_SECONDS = {"h": 3600, "min": 60, "s": 1, "d": 86400}

ERR_OFFLINE = "deviceOffline"
ERR_NOT_AVAILABLE = "actionNotAvailable"
ERR_REMOTE = "remoteSetDisabled"
ERR_NOT_SUPPORTED = "functionNotSupported"


@dataclass
class Appliance:
    """Ein zusammengefasstes Hausgerät."""

    device_id: str
    google_id: str
    google_type: str
    name: str
    nicknames: list[str]
    room: str | None
    manufacturer: str | None
    model: str | None
    entities: dict[str, str] = field(default_factory=dict)
    member_entities: set[str] = field(default_factory=set)
    program_names: dict[str, str] = field(default_factory=dict)
    phase_names: dict[str, str] = field(default_factory=dict)
    active_names: dict[str, str] = field(default_factory=dict)

    # ------------------------------------------------------------ Hilfen
    def _state(self, hass: HomeAssistant, role: str):
        if (entity_id := self.entities.get(role)) is None:
            return None
        return hass.states.get(entity_id)

    def _value(self, hass: HomeAssistant, role: str) -> str | None:
        st = self._state(hass, role)
        return None if st is None or st.state in OFFLINE else st.state

    def traits(self) -> list[str]:
        out = []
        if "power" in self.entities:
            out.append("OnOff")
        if "start" in self.entities or "stop" in self.entities:
            out.append("StartStop")
        if "remaining" in self.entities or "active_program" in self.entities:
            out.append("RunCycle")
        if "program" in self.entities and self.program_names:
            out.append("Modes")
        return [PREFIX_TRAITS + t for t in out]

    # ------------------------------------------------------------ SYNC
    def sync(self, lang: str, report_state: bool = False) -> dict[str, Any]:
        attrs: dict[str, Any] = {}
        if PREFIX_TRAITS + "StartStop" in self.traits():
            attrs["pausable"] = "pause" in self.entities
        if self.program_names:
            attrs["availableModes"] = [
                {
                    "name": "program",
                    "name_values": [
                        {
                            "name_synonym": ["Programm", "Modus"]
                            if lang == "de"
                            else ["program", "mode", "cycle"],
                            "lang": lang,
                        }
                    ],
                    "settings": [
                        {
                            "setting_name": option,
                            "setting_values": [
                                {"setting_synonym": [label], "lang": lang}
                            ],
                        }
                        for option, label in self.program_names.items()
                    ],
                    "ordered": False,
                }
            ]
        device: dict[str, Any] = {
            "id": self.google_id,
            "type": PREFIX_TYPES + self.google_type,
            "traits": self.traits(),
            "name": {"name": self.name, "nicknames": self.nicknames},
            "willReportState": report_state,
            "attributes": attrs,
            "deviceInfo": {
                k: v
                for k, v in (
                    ("manufacturer", self.manufacturer),
                    ("model", self.model),
                )
                if v
            },
        }
        if self.room:
            device["roomHint"] = self.room
        return device

    # ------------------------------------------------------------ QUERY
    def query(self, hass: HomeAssistant, lang: str) -> dict[str, Any]:
        power = self._state(hass, "power")
        op = self._value(hass, "state")
        online = any(
            (st := self._state(hass, r)) is not None and st.state not in OFFLINE
            for r in ("power", "state", "program")
        )
        if not online:
            return {"online": False, "status": "OFFLINE"}

        out: dict[str, Any] = {"online": True, "status": "SUCCESS"}
        if power is not None:
            out["on"] = power.state == "on"
        running = op in RUNNING_STATES if op else False
        if "start" in self.entities or "stop" in self.entities:
            out["isRunning"] = running and op != "pause"
            out["isPaused"] = op == "pause"
        if PREFIX_TRAITS + "RunCycle" in self.traits():
            remaining = self._seconds(hass, "remaining") if running else 0
            program = self._value(hass, "active_program") or self._value(
                hass, "program"
            )
            phase = self._value(hass, "phase")
            cycle = (
                self.phase_names.get(phase or "")
                or self.active_names.get(program or "")
                or self.program_names.get(program or "", "")
            )
            out["currentRunCycle"] = (
                [{"currentCycle": cycle, "lang": lang}] if running and cycle else []
            )
            out["currentTotalRemainingTime"] = remaining or 0
            out["currentCycleRemainingTime"] = remaining or 0
        if self.program_names and (prog := self._value(hass, "program")):
            if prog in self.program_names:
                out["currentModeSettings"] = {"program": prog}
        return out

    def _seconds(self, hass: HomeAssistant, role: str) -> int:
        st = self._state(hass, role)
        if st is None or st.state in OFFLINE:
            return 0
        try:
            value = float(st.state)
        except ValueError:
            return 0
        factor = UNIT_SECONDS.get(st.attributes.get(ATTR_UNIT_OF_MEASUREMENT, "s"), 1)
        return max(0, int(round(value * factor)))

    # ------------------------------------------------------------ EXECUTE
    async def execute(
        self, hass: HomeAssistant, command: str, params: dict[str, Any]
    ) -> None:
        """Einen Google-Befehl ausführen. Wirft ApplianceError bei Problemen."""
        cmd = command.removeprefix(PREFIX_COMMANDS)
        if cmd == "OnOff" and "power" in self.entities:
            service = "turn_on" if params.get("on") else "turn_off"
            await self._call(hass, "switch", service, "power")
            return
        if cmd == "StartStop":
            if params.get("start"):
                if self._value(hass, "remote_start") == "off":
                    raise ApplianceError(ERR_REMOTE)
                await self._press(hass, "start")
            else:
                await self._press(hass, "stop")
            return
        if cmd == "PauseUnpause":
            await self._press(hass, "pause" if params.get("pause") else "resume")
            return
        if cmd == "SetModes":
            program = (params.get("updateModeSettings") or {}).get("program")
            if program not in self.program_names:
                raise ApplianceError(ERR_NOT_SUPPORTED)
            await self._call(
                hass, "select", "select_option", "program", {"option": program}
            )
            return
        raise ApplianceError(ERR_NOT_SUPPORTED)

    async def _press(self, hass: HomeAssistant, role: str) -> None:
        st = self._state(hass, role)
        if st is None or st.state == "unavailable":
            raise ApplianceError(ERR_NOT_AVAILABLE)
        await self._call(hass, "button", "press", role)

    async def _call(
        self,
        hass: HomeAssistant,
        domain: str,
        service: str,
        role: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        if (entity_id := self.entities.get(role)) is None:
            raise ApplianceError(ERR_NOT_SUPPORTED)
        try:
            await hass.services.async_call(
                domain,
                service,
                {ATTR_ENTITY_ID: entity_id, **(data or {})},
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001 – Gerät lehnt ab
            _LOGGER.warning(
                "%s.%s für %s fehlgeschlagen: %s", domain, service, entity_id, err
            )
            raise ApplianceError(ERR_NOT_AVAILABLE) from err


class ApplianceError(Exception):
    """Fehler mit Google-errorCode."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _pretty(option: str) -> str:
    """Fallback-Name aus einem Programmschlüssel."""
    part = option.rsplit("_program_", 1)[-1]
    return part.replace("_", " ").strip().capitalize() or option


async def async_build_appliances(
    hass: HomeAssistant, device_ids: list[str]
) -> dict[str, Appliance]:
    """Geräte aus der Registry zusammensetzen. Schlüssel = Google-ID."""
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    area_reg = ar.async_get(hass)
    lang = (hass.config.language or "en").split("-")[0]
    out: dict[str, Appliance] = {}
    translations: dict[str, dict[str, str]] = {}

    for device_id in device_ids:
        device = dev_reg.async_get(device_id)
        if device is None:
            _LOGGER.warning("Hausgerät %s nicht gefunden", device_id)
            continue
        entries = er.async_entries_for_device(ent_reg, device_id)
        entities: dict[str, str] = {}
        platform = None
        for role, keys in ROLE_KEYS.items():
            for key in keys:
                match = next(
                    (
                        e
                        for e in entries
                        if e.translation_key == key and e.disabled_by is None
                    ),
                    None,
                )
                if match:
                    entities[role] = match.entity_id
                    platform = platform or match.platform
                    break
        if "power" not in entities and "state" not in entities:
            _LOGGER.warning(
                "Gerät %s hat keine erkennbaren Hausgeräte-Entitäten",
                device.name_by_user or device.name,
            )
            continue

        model_key = (device.model or "").lower().replace(" ", "")
        gtype, names = MODEL_TYPES.get(
            model_key, ("WASHER" if "wash" in model_key else "SWITCH", {})
        )
        dev_name = device.name_by_user or device.name or "Hausgerät"
        name = names.get(lang) or names.get("en") or dev_name
        nicknames = [n for n in {dev_name, name} if n]
        area = area_reg.async_get_area(device.area_id) if device.area_id else None

        # Programmnamen in Landessprache aus den Übersetzungen der Integration
        if platform and platform not in translations:
            translations[platform] = await async_get_translations(
                hass, lang, "entity", [platform]
            )
        trans = translations.get(platform or "", {})
        program_names: dict[str, str] = {}
        if (prog_id := entities.get("program")) and (st := hass.states.get(prog_id)):
            for opt in st.attributes.get("options") or []:
                program_names[opt] = trans.get(
                    f"component.{platform}.entity.select.select_program.state.{opt}"
                ) or _pretty(opt)
        phase_names: dict[str, str] = {}
        if (phase_id := entities.get("phase")) and (st := hass.states.get(phase_id)):
            entry = ent_reg.async_get(phase_id)
            tkey = entry.translation_key if entry else ""
            for opt in st.attributes.get("options") or []:
                label = trans.get(
                    f"component.{platform}.entity.sensor.{tkey}.state.{opt}"
                )
                if label and opt != "none":
                    phase_names[opt] = label

        active_names: dict[str, str] = {}
        if (act_id := entities.get("active_program")) and (
            st := hass.states.get(act_id)
        ):
            entry = ent_reg.async_get(act_id)
            tkey = entry.translation_key if entry else ""
            for opt in st.attributes.get("options") or []:
                active_names[opt] = (
                    trans.get(f"component.{platform}.entity.sensor.{tkey}.state.{opt}")
                    or program_names.get(opt)
                    or _pretty(opt)
                )

        google_id = f"{ID_PREFIX}{device_id}"
        out[google_id] = Appliance(
            device_id=device_id,
            google_id=google_id,
            google_type=gtype,
            name=name,
            nicknames=nicknames,
            room=area.name if area else None,
            manufacturer=device.manufacturer,
            model=device.model_id or device.model,
            entities=entities,
            member_entities={e.entity_id for e in entries},
            program_names=program_names,
            phase_names=phase_names,
            active_names=active_names,
        )
    return out


# ---------------------------------------------------------------- Nachrichten
async def async_handle(
    hass: HomeAssistant,
    appliances: dict[str, Appliance],
    message: dict[str, Any],
    core_handler,
) -> dict[str, Any]:
    """Google-Nachricht aufteilen: Hausgeräte selbst, Rest an die Kern-Integration."""
    request_id = message.get("requestId")
    inputs = message.get("inputs") or [{}]
    intent = (inputs[0] or {}).get("intent", "")
    lang = (hass.config.language or "en").split("-")[0]

    if not appliances or intent not in (
        "action.devices.SYNC",
        "action.devices.QUERY",
        "action.devices.EXECUTE",
    ):
        return await core_handler(message)

    if intent == "action.devices.SYNC":
        result = await core_handler(message)
        devices = (result.get("payload") or {}).setdefault("devices", [])
        report = bool(getattr(core_handler, "report_state", False))
        devices.extend(a.sync(lang, report) for a in appliances.values())
        _LOGGER.debug("SYNC Hausgeräte: %s", [a.google_id for a in appliances.values()])
        return result

    payload = inputs[0].get("payload") or {}

    if intent == "action.devices.QUERY":
        wanted = payload.get("devices") or []
        own = [d for d in wanted if d.get("id") in appliances]
        rest = [d for d in wanted if d.get("id") not in appliances]
        result: dict[str, Any] = {"requestId": request_id, "payload": {"devices": {}}}
        if rest:
            sub = _sub_message(message, {"devices": rest})
            result = await core_handler(sub)
            result.setdefault("payload", {}).setdefault("devices", {})
        for d in own:
            result["payload"]["devices"][d["id"]] = appliances[d["id"]].query(
                hass, lang
            )
            _LOGGER.debug(
                "QUERY %s → %s", d["id"], result["payload"]["devices"][d["id"]]
            )
        return result

    # EXECUTE
    own_cmds: list[dict[str, Any]] = []
    rest_cmds: list[dict[str, Any]] = []
    for cmd in payload.get("commands") or []:
        devs = cmd.get("devices") or []
        mine = [d for d in devs if d.get("id") in appliances]
        other = [d for d in devs if d.get("id") not in appliances]
        if mine:
            own_cmds.append({**cmd, "devices": mine})
        if other:
            rest_cmds.append({**cmd, "devices": other})
    result = {"requestId": request_id, "payload": {"commands": []}}
    if rest_cmds:
        result = await core_handler(_sub_message(message, {"commands": rest_cmds}))
        result.setdefault("payload", {}).setdefault("commands", [])
    for cmd in own_cmds:
        for dev in cmd["devices"]:
            appliance = appliances[dev["id"]]
            try:
                for ex in cmd.get("execution") or []:
                    await appliance.execute(
                        hass, ex.get("command", ""), ex.get("params") or {}
                    )
            except ApplianceError as err:
                _LOGGER.info(
                    "EXECUTE %s %s abgelehnt: %s",
                    dev["id"],
                    [e.get("command") for e in cmd.get("execution") or []],
                    err.code,
                )
                result["payload"]["commands"].append(
                    {"ids": [dev["id"]], "status": "ERROR", "errorCode": err.code}
                )
                continue
            state = appliance.query(hass, lang)
            state.pop("status", None)
            _LOGGER.debug("EXECUTE %s ok → %s", dev["id"], state)
            result["payload"]["commands"].append(
                {"ids": [dev["id"]], "status": "SUCCESS", "states": state}
            )
    return result


def _sub_message(message: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    inputs = list(message.get("inputs") or [{}])
    first = dict(inputs[0])
    first["payload"] = payload
    return {**message, "inputs": [first, *inputs[1:]]}


def async_setup_report_state(hass: HomeAssistant, google_config, device_ids):
    """Zustandsänderungen der Hausgeräte aktiv an Google melden."""
    from homeassistant.helpers.event import (  # noqa: PLC0415
        async_call_later,
        async_track_state_change_event,
    )

    lang = (hass.config.language or "en").split("-")[0]
    pending: dict[str, Any] = {"timer": None}

    async def _report(_now=None) -> None:
        pending["timer"] = None
        cache = getattr(google_config, "appliances", None)
        if cache is None:
            cache = await async_build_appliances(hass, device_ids)
            google_config.appliances = cache
        states = {}
        for gid, appliance in cache.items():
            state = appliance.query(hass, lang)
            state.pop("status", None)
            states[gid] = state
        if states and google_config.async_get_agent_users():
            _LOGGER.debug("Report State Hausgeräte: %s", states)
            await google_config.async_report_state_all({"devices": {"states": states}})

    def _schedule(_event=None) -> None:
        if pending["timer"] is None:
            pending["timer"] = async_call_later(hass, 2, _report)

    cache = getattr(google_config, "appliances", None) or {}
    watched: set[str] = set()
    for appliance in cache.values():
        watched |= set(appliance.entities.values())
    if not watched:
        ent_reg = er.async_get(hass)
        for device_id in device_ids:
            watched |= {
                e.entity_id for e in er.async_entries_for_device(ent_reg, device_id)
            }
    unsub = async_track_state_change_event(hass, list(watched), _schedule)
    _schedule()

    def _cancel() -> None:
        unsub()
        if pending["timer"]:
            pending["timer"]()

    return _cancel
