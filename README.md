# Google Assistant UI

Home-Assistant-Integration für **Google Assistant ohne Home Assistant Cloud und ohne YAML**:
„Hey Google, schalte das Licht in der Küche ein“ – über dein **eigenes** Projekt in der
Google Home Developer Console, eingerichtet und verwaltet komplett in der Oberfläche.

Unter der Haube läuft der Code der eingebauten Integration `google_assistant`
(Sync, Abfrage, Steuerung, Zustandsmeldung, Local SDK) – diese Integration ersetzt nur den
`google_assistant:`-Block in der `configuration.yaml` durch Config-Flow und Optionen.

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=rschnappi&repository=google-assistant-hacs&category=integration)
[![Integration hinzufügen](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=google_assistant_ui)

## Was die Integration kann

| Bereich | In Home Assistant |
| --- | --- |
| Verbindung | Projekt-ID + Service-Account per Oberfläche; Anmeldung bei Google wird beim Einrichten geprüft |
| Schlüssel | Service-Account als **Datei in `/config`** (wird bei jedem Start frisch gelesen, nie gespeichert) oder eingefügt |
| Freigaben | Bereiche (Lichter, Klima, Rollos …) freigeben, einzelne Entitäten **zusätzlich freigeben** oder **nie freigeben** |
| Sicherheit | Schalter, Schlösser & Co. standardmäßig **nicht** freigegeben; Konfigurations-, Diagnose- und ausgeblendete Entitäten nie |
| Räume & Namen | kommen aus Home Assistant – Bereiche werden zu Google-Räumen, Aliase zu Alternativnamen |
| PIN | optionale PIN für Schlösser, Alarmanlagen, Tore (Schließen geht ohne) |
| Zustände | Report State: Google kennt immer den aktuellen Zustand |
| Hausgeräte | Home-Connect-Geräte (Waschmaschine, Geschirrspüler, Backofen, Kaffeemaschine …) als **echte Google-Hausgeräte**: Ein/Aus, Start/Stopp/Pause, Programm wählen, Restzeit abfragen |
| Sync | nach jeder Änderung der Freigaben automatisch; zusätzlich Knopf **„Mit Google synchronisieren“** und Dienst `google_assistant_ui.request_sync` |
| Ändern | Projekt/Service-Account per *Neu konfigurieren*, Freigaben per *Konfigurieren* – ohne Neustart |

## Voraussetzungen

- Home Assistant ist von außen per **HTTPS** unter einem Hostnamen erreichbar (z. B. Reverse-Proxy).
- Kein `google_assistant:`-Block in der `configuration.yaml` (die Integration meldet sich, falls doch).
- Wer eingehende Verbindungen nach Ländern filtert: Googles Server müssen den Endpunkt
  `/api/google_assistant` erreichen – Googles IP-Bereiche als Ausnahme eintragen.

## Installation

**HACS:** HACS → ⋮ → *Benutzerdefinierte Repositories* → `https://github.com/rschnappi/google-assistant-hacs`,
Kategorie *Integration* → installieren → HA neu starten.
**Manuell:** `google_assistant_ui.zip` aus dem neuesten [Release](https://github.com/rschnappi/google-assistant-hacs/releases/latest)
nach `/config/custom_components/google_assistant_ui/` entpacken, neu starten.

## Google-Projekt anlegen

In der [Google Home Developer Console](https://console.home.google.com):

1. **Projekt erstellen**, Projekt-ID notieren. *Cloud-to-Cloud-Integration hinzufügen*,
   alle Gerätetypen wählen, ein Icon (144 × 144 px) hochladen.
2. **Account Linking** (`<domain>` = dein externer Hostname):

   | Feld | Wert |
   | --- | --- |
   | OAuth Client ID | `https://oauth-redirect.googleusercontent.com/r/<PROJEKT-ID>` |
   | Client Secret | beliebiger einfacher Text, z. B. `homeassistant` (wird nicht verwendet) |
   | Authorization URL | `https://<domain>/auth/authorize` |
   | Token URL | `https://<domain>/auth/token` |
   | Cloud fulfillment URL | `https://<domain>/api/google_assistant` |
   | Scopes | `email`, `name` |

   „HTTP basic auth“ **nicht** anhaken, Local Fulfillment und App Flip leer lassen, speichern.
   Das Projekt bleibt im Status *Draft* – das ist richtig so.
3. In der Google Cloud Console (gleiches Projekt) die **HomeGraph API** aktivieren.
4. Unter *Anmeldedaten* ein **Service-Konto** mit der Rolle *Service Account Token Creator*
   anlegen, dafür einen **JSON-Schlüssel** erstellen und als `SERVICE_ACCOUNT.json` nach
   `/config` legen (File-Editor-App, Samba …).

## Einrichten

*Einstellungen → Geräte & Dienste → Integration hinzufügen → Google Assistant UI*

| Feld | Bedeutung |
| --- | --- |
| Projekt-ID | aus der Developer Console; leer = aus dem Service-Account übernehmen |
| Service-Account-Datei | Dateiname relativ zu `/config`, Standard `SERVICE_ACCOUNT.json` – **empfohlen** |
| *oder* Service-Account-JSON | Inhalt direkt einfügen – wird dann in `.storage` gespeichert |

Danach in der **Google-Home-App**: *Geräte → Hinzufügen → Funktioniert mit Google Home* →
den Eintrag **`[test] …`** deines Projekts wählen → mit deinem Home-Assistant-Konto anmelden.
Wer Home Assistant als Verknüpfung am Startbildschirm des Handys hat, entfernt diese vorher –
sonst kommt die Anmeldung nicht zur App zurück.

### Freigaben

*Google Assistant UI → Konfigurieren*

| Option | Bedeutung |
| --- | --- |
| Freigegebene Bereiche | alle Entitäten dieser Arten; Standard: Lichter, Klima, Rollos, Ventilatoren, Saugroboter, Szenen, Skripte |
| Hausgeräte (Home Connect) | Geräte aus `homeconnect_ws` oder `home_connect`; ihre Einzel-Entitäten werden dann nicht extra freigegeben |
| Zusätzlich freigeben | einzelne Entitäten auch außerhalb der Bereiche (z. B. eine bestimmte Steckdose) |
| Nie freigeben | sieht Google nie, auch wenn der Bereich freigegeben ist |
| Zustände aktiv melden | empfohlen |
| Matter-Kennungen senden | standardmäßig **aus** – sonst verwirft Google die Geräteliste, wenn das Zuhause dieselben Geräte schon über Matter kennt |
| PIN | für Öffnen/Entriegeln per Sprache; leer = nicht möglich |

Speichern lädt die Integration neu und synchronisiert sofort mit Google.

**Namen & Räume:** Google nimmt den Namen der Entität, ihre **Aliase** (Entität → Einstellungen →
Sprachassistenten) und den **Bereich** als Raum. Alles direkt in Home Assistant pflegen.

### Hausgeräte

Ein gewähltes Hausgerät erscheint bei Google als Waschmaschine, Geschirrspüler, Backofen usw. –
mit Ein/Aus, Start/Stopp/Pause, Programm (Namen aus der Home-Connect-Integration) und Restzeit.

- „Hey Google, wie lange braucht der Geschirrspüler noch?“
- „Hey Google, stell die Waschmaschine auf Baumwolle“
- „Hey Google, starte den Geschirrspüler“ – nur mit aktivem **Fernstart** am Gerät
- „Hey Google, pausiere die Waschmaschine“

### Weitere Personen im Haushalt

Developer Console → Projekt → *IAM* → E-Mail der Person mit Rolle *Projekt → Betrachter*.
Die Person verknüpft dann in ihrer eigenen Google-Home-App wie oben.

## Fehlersuche

| Problem | Lösung |
| --- | --- |
| „Noch nicht verknüpft“ beim Sync-Knopf | Konto in der Google-Home-App verknüpfen (siehe oben) |
| Verknüpfen schlägt fehl | Endpunkt von außen erreichbar? Länder-/IP-Filter? Zertifikat gültig? |
| „nicht erreichbar“, Google-Log zeigt `RPC_ERROR` beim SYNC | „Matter-Kennungen senden“ ausschalten (Standard) |
| Gerät fehlt in Google | Bereich freigegeben? Entität ausgeblendet oder Diagnose? Dann „Zusätzlich freigeben“ |
| `google_assistant:` in YAML | Block entfernen, neu starten |

Debug-Log:

```yaml
logger:
  logs:
    homeassistant.components.google_assistant: debug
    custom_components.google_assistant_ui: debug
```

## Entwicklung

Push auf einen Branch → CI (Syntax, Übersetzungen, hassfest, HACS, Tests) → bei Grün automatisch
PR, Squash-Merge und Release. Versionssprung aus den Commit-Nachrichten
(`feat` → minor, `BREAKING`/`!:` → major, sonst patch; `[skip release]` → kein Release).

```bash
pip install -r requirements_test.txt
pytest
```

## Lizenz

MIT
