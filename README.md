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

## Produktiv einrichten – damit du keine Deals verpasst

Der Demo-Start zeigt nur, dass alles läuft. Produktiv heißt: echte Provider,
engerer Scan-Takt, Alarm-Schwellen bewusst gewählt, Telegram aktiv und ein
Wächter, der merkt, wenn der Radar still ausfällt.

### 1. Demo aus, echte Provider an

Im CT die Env-Datei editieren (Keys **nicht** als Installer-Flag in der
Shell-History lassen — lieber hier eintragen):

```bash
pct exec <ID> -- nano /etc/reiseradar/reiseradar.env
pct exec <ID> -- systemctl restart reiseradar
```

- Zeile `REISERADAR_DEMO_MODE=1` **löschen** (ein `--update` ohne `--demo`
  entfernt sie nicht von selbst).
- **Kostenlos starten:** gar nichts eintragen → nur der RSS-Sensor läuft
  (fly4free, travel_free, holiday_pirates).
- **Empfohlen (echte Hotelpreise):** `TREG_TOKEN=…` (DataForSEO via treg)
  oder `DATAFORSEO_LOGIN`/`DATAFORSEO_PASSWORD` (direkt) eintragen.
- **SerpApi nur bewusst aktivieren:** Ist `SERPAPI_KEY` gesetzt, sucht
  SerpApi bei *jedem* Scan alle Fenster ($0,015/Call) — das ist der
  teuerste Posten. Für Routine-Scans weglassen oder die Provider fixieren:

  ```ini
  # /etc/reiseradar/reiseradar.env
  REISERADAR_PROVIDERS=rss,dataforseo
  ```

### 2. Scan-Takt und Kosten im Griff

`scan_interval_hours` in `config.json` (wirkt ab dem nächsten Scan, kein
Restart nötig). Faustregeln:

| Setup | Intervall | API-Calls/Tag¹ | Kosten/Monat¹ | Deal-Fenster |
|---|---|---|---|---|
| Nur RSS (keylos) | 6 h | 0 | **0 €** | Blog-Deals bis zu 6 h alt |
| RSS + DataForSEO | **12 h (Empfehlung)** | ~40 | ~$4,80 | Fehlerpreise bleiben selten >12 h |
| RSS + DataForSEO, sparsam | 24 h | ~20 | ~$2,40 | Preisänderungen im Tagesrhythmus |
| SerpApi zusätzlich aktiv | 12 h | +40 SerpApi | +~$18 | nur wenn gezielt gewollt |

¹ Basis: 10 Ziele × 2 Fenster = 20 Fenster/Scan (`max_windows_per_scan: 24`),
Preise Stand Dez. 2026. Weniger als 6 h Abstand lohnt kaum: API-Guthaben
und Provider-Limits fressen den Gewinn, Fehlerpreise sind auch nach
6–12 h fast immer noch da — oder schon lange weg.

### 3. Ziele schärfen (`/var/lib/reiseradar/config.json`)

- `destinations[].location_name` muss zu DataForSEOs Ortsliste passen
  (Format `Stadt,Region,Land`, z. B. `Prague,Prague,Czech Republic`).
  Bei Nulltreffern eines Ziels zuerst diese Schreibweise prüfen.
- `base_nightly_eur` realistisch setzen: Solange ein Ziel <3 historische
  Beobachtungen hat, misst der Rabatt gegen diesen Wert. Nach ~3 Scans
  übernimmt der echte Median (90 Tage) — Fehl-Baselines korrigieren sich
  dann selbst, vorher sind Rabatte nur Richtwerte.
- `min_rating` (z. B. 8,0) filtert im DataForSEO-Task. RSS-Treffer sind
  ungefilterte Blog-Deals und werden separat gekennzeichnet.
- `offset_days` = flexible Abreisetage (Rotation pro Scan, z. B.
  `[3, 7, 14, 21, 35]`); `stay_nights`, `adults`, `children_ages` wie verreist wird.

### 4. Alarm-Schwellen (Telegram) bewusst einstellen

Nur Deals **innerhalb der Top 10 des Scans**, die beide Schwellen reißen,
gehen raus — und pro Angebot höchstens 1×/Tag (kein Spam durch Wiederholung):

| Profil | `notify_min_discount_pct` | `notify_min_score` | Effekt |
|---|---|---|---|
| Entspannt (Default) | 20 | 75 | nur klare Ausreißer |
| Aufmerksam (Empfehlung) | 15 | 65 | auch gute Wochenend-Deals |
| Feueralarm | 30 | 85 | nur Fehlerpreise & extreme Fälle |

### 5. Telegram in 3 Minuten

1. In Telegram `@BotFather` → `/newbot` → Token kopieren.
2. Dem neuen Bot **eine Nachricht schreiben** (sonst darf er nicht posten),
   Chat-ID z. B. über `@userinfobot` ablesen.
3. In `/etc/reiseradar/reiseradar.env` eintragen und Dienst neu starten:

   ```ini
   TELEGRAM_BOT_TOKEN=123456:ABC…
   TELEGRAM_CHAT_ID=987654321
   ```

4. Test: Im Dashboard „Jetzt scannen" — kommt nur dann eine Nachricht,
   wenn ein Top-10-Angebot die Schwellen reißt. Zum reinen Funktionstest
   Schwellen temporär senken (z. B. 0/0), einen Scan fahren, dann zurückstellen.

Ohne Telegram läuft der Radar trotzdem: Dashboard + Top-Deals morgens
anschauen reicht — aber Fehlerpreise ohne Push verpasst man eher.

### 6. Wächter gegen stilles Ausfallen (auf dem Proxmox-Host)

Der Radar selbst meldet Ausfälle nicht. Ein Cron auf dem Host genügt:

```bash
cat > /etc/cron.d/reiseradar-check <<'EOF'
# ReiseRadar: Health + Scan-Frische prüfen (2× täglich; 26 h = Intervall 24 h + Puffer, sonst anpassen)
0 8,20 * * * root curl -fsS http://<CT-IP>:8795/api/health >/dev/null || logger -t reiseradar "DOWN: Health nicht erreichbar"
0 8,20 * * * root python3 -c "import json,urllib.request,datetime; d=json.load(urllib.request.urlopen('http://<CT-IP>:8795/api/status',timeout=10)); t=d['last_scan']['finished_at']; age=(datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(t)).total_seconds(); exit(0 if age<93600 else 1)" || logger -t reiseradar "DOWN: kein frischer Scan (Scheduler tot?)"
EOF
```

(Für Push statt Syslog: in der Zeile `logger …` z. B. durch einen
ntfy-Webhook-Aufruf ersetzen.) Zusätzlich `/api/status` im Blick behalten:
`last_scan.finished_at` darf nie älter als ~2× `scan_interval_hours` sein —
sonst scannt der Scheduler nicht mehr (Logs: `journalctl -u reiseradar`).

### 7. Go-live-Checkliste

1. Installiert (ohne `--demo` oder Demo-Zeile aus der Env entfernt).
2. `config.json`: Ziele, Fenster, Interval, Schwellen nach Tabelle oben.
3. Keys in `reiseradar.env`, `REISERADAR_PROVIDERS` gesetzt (SerpApi aus, außer gewollt).
4. `systemctl restart reiseradar` → `curl http://<CT-IP>:8795/api/health` = ok.
5. Manueller Scan: `errors` leer, `by_source` ohne `demo`, Top-Deals plausibel.
6. Telegram-Testlauf mit temporär gesenkten Schwellen, danach zurückgestellt.
7. Host-Cron-Wächter aktiv.
8. Ersten guten Stand sichern: `pct snapshot <ID> reiseradar-v1` (DB + Config).
9. Nach 2–3 Tagen: Historie/Baselines prüfen (`/api/history?destination=…`),
   `base_nightly_eur` und Schwellen nachjustieren.
10. Updates nur über den Einzeiler `--update` (Config/DB/Env bleiben erhalten),
    danach ein Test-Scan.

> **Sicherheit produktiv:** Dashboard nur im LAN/VPN betreiben — es hat
> kein Login. Wer den Scan-/Config-Zugriff zusätzlich schützen will, setzt
> `REISERADAR_API_TOKEN` (Header `X-Api-Token`); der Scan-Button im
> Dashboard sendet dann keinen Token und schlägt fehl (Scans dann per
> `curl -H "X-Api-Token: …" -X POST http://<CT-IP>:8795/api/scan` auslösen).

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

bash harness/run.sh                                          # 34 Mock-Installer-Checks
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
