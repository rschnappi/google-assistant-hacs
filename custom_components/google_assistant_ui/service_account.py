"""Service-Account laden und prüfen."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aiohttp import ClientError, ClientResponseError
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_SA_FILE, CONF_SA_JSON


class ServiceAccountError(Exception):
    """Service-Account fehlt oder ist ungültig. ``key`` = Übersetzungsschlüssel."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(key)
        self.key = key
        self.detail = detail


def _parse(raw: str) -> dict[str, Any]:
    # BOM, Leerzeichen und Text vor/nach dem Objekt (z. B. beim Hochladen
    # am Handy oder Kopieren) tolerieren
    raw = raw.lstrip("\ufeff").strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start > 0 or (end != -1 and end < len(raw) - 1):
        raw = raw[start : end + 1] if start != -1 and end > start else raw
    try:
        data = json.loads(raw)
    except ValueError as err:
        line = getattr(err, "lineno", "?")
        col = getattr(err, "colno", "?")
        raise ServiceAccountError(
            "sa_invalid_json", f"Zeile {line}, Spalte {col}, {len(raw)} Zeichen"
        ) from err
    if (
        not isinstance(data, dict)
        or not data.get("private_key")
        or not data.get("client_email")
    ):
        raise ServiceAccountError("sa_missing_keys")
    return data


def _read_file(config_dir: str, name: str) -> str:
    base = Path(config_dir).resolve()
    path = (base / name).resolve()
    # nur Dateien innerhalb von /config zulassen
    if base not in path.parents and path != base:
        raise ServiceAccountError("sa_file_outside_config")
    if not path.is_file():
        raise ServiceAccountError("sa_file_not_found")
    return path.read_text(encoding="utf-8-sig", errors="replace")


async def async_load_service_account(
    hass: HomeAssistant, data: dict[str, Any]
) -> dict[str, Any]:
    """Service-Account aus eingefügtem JSON oder aus einer Datei in /config lesen.

    Bei der Datei-Variante wird der Schlüssel bei jedem Start frisch gelesen und
    nie in Home Assistant gespeichert.
    """
    if raw := (data.get(CONF_SA_JSON) or "").strip():
        return _parse(raw)
    if name := (data.get(CONF_SA_FILE) or "").strip():
        raw = await hass.async_add_executor_job(
            _read_file, hass.config.config_dir, name
        )
        return _parse(raw)
    raise ServiceAccountError("sa_required")


async def async_test_homegraph_login(hass: HomeAssistant, sa: dict[str, Any]) -> None:
    """Mit dem Service-Account ein HomeGraph-Token holen (Anmeldeprüfung)."""
    # Interne Helfer der eingebauten Integration – gleicher Code wie im Betrieb.
    from homeassistant.components.google_assistant.http import (  # noqa: PLC0415
        _get_homegraph_jwt,
        _get_homegraph_token,
    )

    try:
        jwt_signed = _get_homegraph_jwt(
            dt_util.utcnow(), sa["client_email"], sa["private_key"]
        )
    except Exception as err:  # noqa: BLE001 – kaputter Schlüssel
        raise ServiceAccountError("sa_invalid_key") from err
    try:
        token = await _get_homegraph_token(hass, jwt_signed)
    except ClientResponseError as err:
        raise ServiceAccountError("auth_failed") from err
    except (ClientError, TimeoutError) as err:
        raise ServiceAccountError("cannot_connect") from err
    if not isinstance(token, dict) or "access_token" not in token:
        raise ServiceAccountError("auth_failed")
