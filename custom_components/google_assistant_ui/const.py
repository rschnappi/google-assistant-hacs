"""Konstanten für Google Assistant UI."""

from __future__ import annotations

DOMAIN = "google_assistant_ui"
TITLE = "Google Assistant UI"

# Config-Entry-Daten (Verbindung)
CONF_PROJECT_ID = "project_id"
CONF_SA_FILE = "service_account_file"
CONF_SA_JSON = "service_account_json"

# Optionen (Freigabe & Verhalten)
CONF_REPORT_STATE = "report_state"
CONF_EXPOSED_DOMAINS = "exposed_domains"
CONF_INCLUDE_ENTITIES = "include_entities"
CONF_EXCLUDE_ENTITIES = "exclude_entities"
CONF_SECURE_DEVICES_PIN = "secure_devices_pin"

DEFAULT_SA_FILE = "SERVICE_ACCOUNT.json"
DEFAULT_REPORT_STATE = True

# Bewusst konservativ: Schalter, Schlösser, Alarmanlagen & Co. werden
# nur einzeln über „Zusätzlich freigeben“ an Google gegeben.
DEFAULT_EXPOSED_DOMAINS = [
    "light",
    "climate",
    "cover",
    "fan",
    "vacuum",
    "scene",
    "script",
]

# Domains, die Google Assistant überhaupt abbilden kann
SUPPORTED_DOMAINS = [
    "alarm_control_panel",
    "binary_sensor",
    "button",
    "camera",
    "climate",
    "cover",
    "event",
    "fan",
    "group",
    "humidifier",
    "input_boolean",
    "input_button",
    "input_select",
    "lawn_mower",
    "light",
    "lock",
    "media_player",
    "scene",
    "script",
    "select",
    "sensor",
    "switch",
    "vacuum",
    "valve",
    "water_heater",
]

SERVICE_REQUEST_SYNC = "request_sync"
