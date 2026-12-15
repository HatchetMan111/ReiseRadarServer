# 🌙 ReiseRadar – täglicher Hotel-Deal-Radar (Proxmox LXC)

**Repo:** [github.com/HatchetMan111/ReiseRadarServer](https://github.com/HatchetMan111/ReiseRadarServer) · App-Name im CT: `reiseradar` · Port **8795**

Findet automatisch die besten Hotel-Angebote für deine Wunschziele — bewertet
nicht nach „billigstem Zimmer", sondern nach **Preisnachlass gegen den
Ziel-Median** (Anomalie-Score). Läuft nachts im eigenen LXC, zeigt die
Top-Deals im Dashboard und alarmiert optional per Telegram.

![Dashboard (Demo-Daten)](reiseradar-dashboard-demo.png)

## Was es ist

Ein schlanker Python/FastAPI-Service (SQLite, kein Docker im CT nötig):

```
nachts (Scheduler, Standard 24 h)
  └─ Provider holen Angebote für Ziel × flexible Datenfenster
       ├─ RSS-Sensor (keylos): fly4free · travel_free · holiday_pirates
       ├─ DataForSEO Google Hotels (direkt oder via treg-Token)
       └─ SerpApi Google Hotels (optional, zur Verifikation)
  └─ Scoring: Rabatt vs. 30-Tage-Median + Bewertung + Stornofreiheit → 0–100
  └─ SQLite-Historie (wird mit jedem Scan besser)
  └─ Dashboard + optionale Telegram-Nachricht nur bei echten Ausreißern
```

## Installation (Proxmox-Host, als root)

Per Einzeiler:

```bash
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/ReiseRadarServer/main/install/reiseradar.sh)"
```

Oder aus einem lokalen Clone auf dem Host (nimmt die lokalen Quellen):

```bash
git clone https://github.com/HatchetMan111/ReiseRadarServer.git
cd ReiseRadarServer
bash install/reiseradar.sh --demo        # --demo = Beispielangebote zum Kennenlernen
```

Der Installer erstellt einen unprivilegierten LXC (nächste freie ID,
Template debian-12, Storage automatisch — `data`/`local-lvm` bevorzugt),
installiert die App nach `/opt/reiseradar`, Daten nach `/var/lib/reiseradar`
(`config.json`, `deals.db`), Secrets nach `/etc/reiseradar/reiseradar.env`
und startet den systemd-Dienst `reiseradar` auf Port **8795**.

### Optionen

| Flag | Bedeutung |
|---|---|
| `--id ID` | Container-ID (Default: nächste freie) |
| `--hostname NAME` | Default `reiseradar` |
| `--port PORT` | Web-Port (Default 8795) |
| `--ip CIDR --gw IP` | Statische IP statt DHCP |
| `--storage NAME` `--memory MB` `--cores N` `--disk GB` | Ressourcen |
| `--demo` | Demo-Modus mit Beispielangeboten (keine echten Preise!) |
| `--treg-token T` | DataForSEO über treg (ein Token für den Katalog) |
| `--dataforseo-login U --dataforseo-password P` | DataForSEO-Direktzugang |
| `--serpapi-key K` | SerpApi-Key |
| `--telegram-token T --telegram-chat ID` | Telegram-Alarm bei Top-Deals |
| `--api-token T` | Schutz für `POST /api/scan` + `PUT /api/config` (Header `X-Api-Token`) |
| `--update` | Aktualisieren (Config + DB bleiben erhalten) |
| `--status` | Status + Health anzeigen |
| `--uninstall --yes` | Container löschen |

> **Sicherheit:** Das Dashboard ist ohne Login (LAN-Ansicht wie bei anderen
> Homelab-UIs). **Nicht ins Internet exponieren.** Für schreibende Zugriffe
> optional `--api-token` setzen.

## Konfiguration

`config.json` im CT (`/var/lib/reiseradar/config.json`), per Dashboard-Umweg
oder `PUT /api/config` änderbar. Enthält u. a.:

- `destinations`: Ziele mit `name`, Aliasen (für RSS-Erkennung),
  `location_name` (DataForSEO-Ortsname) und `base_nightly_eur`
  (Baseline, solange noch keine Historie existiert)
- `stay_nights`, `adults`, `children_ages`, `currency`, `min_rating`
- `offset_days`: flexible Abflugtage in der Zukunft (Rotation pro Scan)
- `max_windows_per_scan`: Kostenbremse für API-Provider
- `scan_interval_hours`: Standard 24
- `notify_min_discount_pct` / `notify_min_score`: Alarm-Schwellen (Telegram)

Secrets stehen **nur** in `/etc/reiseradar/reiseradar.env` (chmod 600) —
nie in der config.json und nie in API-Antworten.

## Provider & Kosten

| Provider | Zugang | Preis (Stand Dez. 2026) | Zweck |
|---|---|---|---|
| RSS (fly4free/travel_free/holiday_pirates) | keylos | 0 € | Flash-Sale-Sensor; Preise = Pauschale ÷ 7 Nächte (gekennzeichnet) |
| DataForSEO direkt | Login/Passwort | ~$0,004/Call (depth 18) | Strukturierte Google-Hotels mit Datum/Gäste/Sortierung |
| DataForSEO via treg | `TREG_TOKEN` | wie Katalogpreis | ohne zweiten Account |
| SerpApi | `SERPAPI_KEY` | 0,015 $/Call | Verifikation einzelner Finalisten |
| Demo | `--demo` | 0 € | Beispielangebote, klar als Demo gekennzeichnet |

Mit der Standard-Rotation (24 Fenster/Scan, 1× täglich) bleibt der
API-Anteil im Cent-Bereich pro Tag. RSS-Treffer sind Paketschätzungen
und werden im Scoring separat gekennzeichnet (`package_est_7n`).

## API

| Endpunkt | Beschreibung |
|---|---|
| `GET /api/health` | Health + Provider-Status (ohne Secrets) |
| `GET /api/status` | Zähler, letzter Scan, Ziele, Fensteranzahl |
| `POST /api/scan` | Scan sofort ausführen (optional token-geschützt) |
| `GET /api/deals/top?limit=10` | Top-Deals des letzten Scans (Score-sortiert) |
| `GET /api/deals?limit=50&destination=Prag` | Neueste Angebote |
| `GET /api/history?destination=Prag` | Preis-Historie (chronologisch) |
| `GET/PUT /api/config` | Konfiguration (PUT token-geschützt, falls gesetzt) |

## Betrieb

```bash
pct exec <ID> -- systemctl status reiseradar
pct exec <ID> -- journalctl -u reiseradar -f
pct exec <ID> -- nano /var/lib/reiseradar/config.json
pct exec <ID> -- nano /etc/reiseradar/reiseradar.env   # danach: systemctl restart reiseradar
```

Daten: `/var/lib/reiseradar/deals.db` (SQLite), Konfig daneben.
Nach `--update` bleiben beide erhalten.

## Entwicklung & Tests

```bash
python3 -m venv venv && venv/bin/pip install -r requirements-dev.txt
REISERADAR_DEMO_MODE=1 venv/bin/python -m pytest tests -q     # 11 Unit/API-Tests

bash harness/run.sh                                          # 33 Mock-Installer-Checks
```

Der Harness mockt `pct/pvesh/pveam/pvesm/apt-get/systemctl` und führt das
Inner-Installationsscript echt gegen eine Mock-Root aus (Create-Parameter,
Unit-Datei, Config-Erhalt beim Update, Status/Uninstall, Root-/Existenz-Guard).

Erster Start ohne Keys: `--demo` ankreuzen **oder** einfach nur den
RSS-Sensor laufen lassen (Standard). Für echte Hotelpreise DataForSEO
oder SerpApi in die `.env` eintragen.

## Ehrliche Grenzen

- Preise sind Momentaufnahmen; Verfügbarkeit kann sich ändern.
- RSS-Paketpreise sind Schätzungen (÷7 Nächte) und nie die Basis für einen Alarm ohne Plausibilität.
- DataForSEO-`location_name` muss zu deren Ortsliste passen — bei abweichenden
  Schreibweisen in der config.json anpassen (Parser ist defensiv gegen Feldvarianten).
- Es wird **nichts automatisch gebucht** — nur gesucht, bewertet und verlinkt.

## Lizenz

MIT (siehe `LICENSE`). Eigene Entwicklung, inspiriert von den im Test
evaluierten Projekten Walkabout & TravelPlan (siehe Grace-Notes unten).

*Design-Notizen aus den Vortests: Walkabouts RSS+Anomalie-Idee,
TravelPlans ehrliche „unvollständig"-Warnungen und Provider-Trennung.*
