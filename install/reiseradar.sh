#!/usr/bin/env bash
# =============================================================================
#  🌙 ReiseRadar – One-Click-Installer (Proxmox VE)
#  https://github.com/HatchetMan111/ReiseRadarServer
#
#  Erstellt einen unprivilegierten LXC-Container und installiert darin
#  ReiseRadar: den täglichen Hotel-Deal-Radar fürs Homelab (eigene Entwicklung,
#  Python/FastAPI + SQLite). Er scannt nachts flexible Reisefenster, bewertet
#  Angebote gegen den Ziel-Median (Anomalie-Score) und zeigt die Top-Deals
#  im Dashboard (Standard-Port 8795) – optional mit Telegram-Alarm.
#
#  Provider (alle optional, ohne Keys läuft der RSS-Sensor + Demo-Modus):
#    - RSS         keylos (fly4free, travel_free, holiday_pirates)
#    - DataForSEO  direkt (DATAFORSEO_LOGIN/PASSWORD) oder über treg (TREG_TOKEN)
#    - SerpApi     SERPAPI_KEY (Google Hotels, zur Verifikation)
#
#  Installation (auf dem Proxmox-Host als root):
#    bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/ReiseRadarServer/main/install/reiseradar.sh)"
#
#  Mit Optionen (hinter dem schließenden Anführungszeichen):
#    ... " --id 240 --port 8795 --demo
#    ... " --treg-token DEIN_TOKEN --telegram-token X --telegram-chat Y
#  Update / Deinstall / Status:
#    ... " --update | ... " --uninstall --yes | ... " --status
# =============================================================================

# shellcheck disable=SC1111  # deutsche Anführungszeichen sind Absicht
set -Eeuo pipefail

# ── Defaults ────────────────────────────────────────────────────────────────
INSTALLER_VERSION="1.0.0"
APP_NAME="reiseradar"
REPO_OWNER="HatchetMan111"
REPO_NAME="ReiseRadarServer"
REPO_REF="main"
APP_DIR="/opt/reiseradar"
DATA_DIR="/var/lib/reiseradar"
CONF_DIR="/etc/reiseradar"
UNIT_FILE="/etc/systemd/system/reiseradar.service"
SERVICE_USER="reiseradar"
CT_ID=""
CT_HOSTNAME="reiseradar"
CT_STORAGE=""
CT_ROOTFS=8
CT_CORES=1
CT_MEMORY=1024
CT_SWAP=512
CT_BRIDGE="vmbr0"
CT_IP="dhcp"
CT_GATEWAY=""
PORT=8795
MODE="install"
ASSUME_YES=false
DEMO_MODE=""
# Secrets (leer = nicht gesetzt; lieber nachträglich in die .env im CT schreiben)
DATAFORSEO_LOGIN="${DATAFORSEO_LOGIN:-}"
DATAFORSEO_PASSWORD="${DATAFORSEO_PASSWORD:-}"
TREG_TOKEN="${TREG_TOKEN:-}"
SERPAPI_KEY="${SERPAPI_KEY:-}"
TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-}"
TELEGRAM_CHAT_ID="${TELEGRAM_CHAT_ID:-}"
REISERADAR_API_TOKEN="${REISERADAR_API_TOKEN:-}"
SOURCE_TARBALL_URL="https://codeload.github.com/${REPO_OWNER}/${REPO_NAME}/tar.gz/refs/heads/${REPO_REF}"
TMP_DIR=""
LOG_FILE="/tmp/${APP_NAME}-installer-$(date +%Y%m%d-%H%M%S).log"
# shellcheck disable=SC2016
ONE_LINER='bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/ReiseRadarServer/main/install/reiseradar.sh)"'

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; CYAN='\033[0;36m'; NC='\033[0m'; BOLD='\033[1m'

info()  { echo -e "${BLUE}ℹ${NC}  $1"; }
ok()    { echo -e "${GREEN}✔${NC}  $1"; }
warn()  { echo -e "${YELLOW}⚠${NC}  $1"; }
err()   { echo -e "${RED}✘${NC}  $1" >&2; }
die()   { err "$1"; exit 1; }
header(){ echo -e "\n${CYAN}${BOLD}━━━ $1 ━━━${NC}"; }

usage() {
  cat <<EOF
ReiseRadar-Installer v${INSTALLER_VERSION}

Aufruf:
  $ONE_LINER
  ... " [Optionen]

Optionen:
  --id ID                 Container-ID (Default: nächste frei, per pvesh)
  --hostname NAME         Hostname im CT (Default: reiseradar)
  --storage NAME          Storage für rootfs (Default: automatisch)
  --memory MB             RAM (Default: 1024)
  --cores N               CPU-Kerne (Default: 1)
  --disk GB               Rootfs-Größe (Default: 8)
  --port PORT             Web-Port im CT (Default: 8795)
  --ip CIDR               Statische IP statt DHCP, z. B. 10.120.1.240/24
  --gw IP                 Gateway bei statischer IP
  --bridge NAME           Bridge (Default: vmbr0)
  --demo                  Demo-Modus mit Beispielangeboten (keine echten Preise)
  --treg-token TOKEN      treg-Token für DataForSEO via treg.to
  --dataforseo-login U    DataForSEO Direkt-Login ...
  --dataforseo-password P ... und Passwort
  --serpapi-key KEY       SerpApi-Key (Google Hotels)
  --telegram-token T      Telegram-Bot-Token (Alarm bei Top-Deals)
  --telegram-chat ID      Telegram-Chat-ID
  --api-token TOKEN       Optionaler Schutz für POST /api/scan + PUT /api/config
  --update                Bestehenden Container aktualisieren (Config bleibt)
  --uninstall --yes       Container löschen
  --status                Status + Health prüfen
  -h, --help              Diese Hilfe

Hinweis: Keys lieber als Umgebungsvariablen übergeben oder danach in
  pct exec <ID> -- nano $CONF_DIR/reiseradar.env
eintragen (dann: systemctl restart reiseradar im CT).
EOF
}

# ── Argumente ───────────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --id) CT_ID="${2:-}"; shift 2 ;;
    --hostname) CT_HOSTNAME="${2:-}"; shift 2 ;;
    --storage) CT_STORAGE="${2:-}"; shift 2 ;;
    --memory) CT_MEMORY="${2:-}"; shift 2 ;;
    --cores) CT_CORES="${2:-}"; shift 2 ;;
    --disk) CT_ROOTFS="${2:-}"; shift 2 ;;
    --port) PORT="${2:-}"; shift 2 ;;
    --ip) CT_IP="${2:-}"; shift 2 ;;
    --gw) CT_GATEWAY="${2:-}"; shift 2 ;;
    --bridge) CT_BRIDGE="${2:-}"; shift 2 ;;
    --demo) DEMO_MODE="1"; shift ;;
    --treg-token) TREG_TOKEN="${2:-}"; shift 2 ;;
    --dataforseo-login) DATAFORSEO_LOGIN="${2:-}"; shift 2 ;;
    --dataforseo-password) DATAFORSEO_PASSWORD="${2:-}"; shift 2 ;;
    --serpapi-key) SERPAPI_KEY="${2:-}"; shift 2 ;;
    --telegram-token) TELEGRAM_BOT_TOKEN="${2:-}"; shift 2 ;;
    --telegram-chat) TELEGRAM_CHAT_ID="${2:-}"; shift 2 ;;
    --api-token) REISERADAR_API_TOKEN="${2:-}"; shift 2 ;;
    --update) MODE="update"; shift ;;
    --uninstall) MODE="uninstall"; shift ;;
    --status) MODE="status"; shift ;;
    --yes) ASSUME_YES=true; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unbekannte Option: $1 (--help für Übersicht)" ;;
  esac
done

mkdir -p "$(dirname "$LOG_FILE")" 2>/dev/null || true
exec > >(tee "$LOG_FILE") 2>&1

cleanup() {
  if [[ -n "${TMP_DIR:-}" && -d "$TMP_DIR" ]]; then rm -rf "$TMP_DIR"; fi
  sleep 0.3 2>/dev/null || true
}
trap cleanup EXIT

on_error() {
  local code=$?
  err "Installer fehlgeschlagen (Exit $code, Zeile ${BASH_LINENO[0]:-?})."
  err "Log: $LOG_FILE"
  if [[ -n "${CT_ID:-}" ]] && command -v pct >/dev/null 2>&1; then
    err "Container-Log: pct exec $CT_ID -- journalctl -u $APP_NAME -e --no-pager | tail -50"
  fi
  exit "$code"
}
trap on_error ERR

# ── Helfer ──────────────────────────────────────────────────────────────────
check_root() {
  if [[ "$(id -u)" != "0" && "${REISERADAR_ALLOW_NONROOT:-0}" != "1" ]]; then
    die "Bitte als root auf dem Proxmox-Host ausführen."
  fi
}

check_commands() {
  local missing=()
  for c in pct pvesh pvesm pveam curl tar; do
    command -v "$c" >/dev/null 2>&1 || missing+=("$c")
  done
  [[ ${#missing[@]} -eq 0 ]] || die "Fehlende Befehle auf dem Host: ${missing[*]}"
}

find_ct_by_hostname() {
  pct list 2>/dev/null | awk -v n="$CT_HOSTNAME" '$NF==n {print $1; exit}'
}

next_id() {
  local id=""
  id=$(pvesh get /cluster/nextid 2>/dev/null | tr -d '[:space:]' || true)
  if [[ -z "$id" || ! "$id" =~ ^[0-9]+$ ]]; then
    id=$(pct list 2>/dev/null | awk 'NR>1 && $1+0>max {max=$1} END {print max+100}')
  fi
  echo "$id"
}

detect_storage() {
  if [[ -n "$CT_STORAGE" ]]; then echo "$CT_STORAGE"; return; fi
  local avail="" pref
  for pref in data local-lvm local; do
    avail=$(pvesm status 2>/dev/null | awk -v s="$pref" '$1==s {print $6; exit}')
    if [[ -n "$avail" && "$avail" =~ ^[0-9]+$ ]]; then echo "$pref"; return; fi
  done
  echo "local"
}

template_name() {
  local name=""
  name=$(pveam available 2>/dev/null | grep -E "debian-12-standard" | tail -1 | awk '{print $2}')
  [[ -n "$name" ]] || name="debian-12-standard_12.7-1_amd64.tar.zst"
  if ! pveam list local 2>/dev/null | grep -qF "$name"; then
    info "Lade Template $name …" >&2
    pveam download local "$name" >/dev/null
  fi
  echo "$name"
}

ct_is_running() { pct status "$1" 2>/dev/null | grep -q "status: running"; }

wait_for_ct_ip() {
  local id="$1" ip="" waited=0
  while [[ $waited -lt 60 ]]; do
    ip=$(pct exec "$id" -- hostname -I 2>/dev/null | awk '{print $1}' || true)
    [[ -n "$ip" ]] && { echo "$ip"; return; }
    sleep 2; waited=$((waited+2))
  done
  die "Container $id hat nach 60 s keine IP (Bridge/Netz prüfen: pct exec $id -- ip a)"
}

source_tarball() {
  local out="$TMP_DIR/src.tgz" script_dir=""
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." 2>/dev/null && pwd || true)"
  if [[ -n "${LOCAL_SRC_DIR:-}" ]]; then
    script_dir="$LOCAL_SRC_DIR"
  fi
  if [[ -n "$script_dir" && -f "$script_dir/app/main.py" ]]; then
    info "Nutze lokale Quellen: $script_dir" >&2
    tar czf "$out" --exclude=.git --exclude=venv --exclude=data --exclude='*/__pycache__' --exclude=.pytest_cache -C "$script_dir" .
  else
    info "Lade Quellen von GitHub …" >&2
    curl -fsSL "$SOURCE_TARBALL_URL" -o "$out"
  fi
  # Nicht direkt pipen: pipefail + grep -q erzeugt SIGPIPE-Races mit tar
  tar tzf "$out" > "$TMP_DIR/tar.list"
  grep -q "app/main\.py" "$TMP_DIR/tar.list" || die "Quell-Tarball enthält kein app/main.py"
  echo "$out"
}

write_inner_script() {
  cat > "$TMP_DIR/setup-inner.sh" <<'INNER'
#!/usr/bin/env bash
# ReiseRadar CT-Installer (wird per pct push in den Container kopiert)
set -Eeuo pipefail
APP_DIR="${APP_DIR:-/opt/reiseradar}"
DATA_DIR="${DATA_DIR:-/var/lib/reiseradar}"
CONF_DIR="${CONF_DIR:-/etc/reiseradar}"
UNIT_FILE="${UNIT_FILE:-/etc/systemd/system/reiseradar.service}"
SERVICE_USER="${SERVICE_USER:-reiseradar}"
PORT="${PORT:-8795}"
MODE="${MODE:-install}"
SRC_TGZ="${SRC_TGZ:-/tmp/reiseradar-src.tgz}"
ENV_FILE="${CONF_DIR}/reiseradar.env"

echo "== ReiseRadar im Container ($MODE) =="
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip curl ca-certificates tar >/dev/null

id "$SERVICE_USER" >/dev/null 2>&1 || \
  useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"

mkdir -p "$APP_DIR" "$DATA_DIR" "$CONF_DIR" "$(dirname "$UNIT_FILE")"
EXTRACT_DIR="$(mktemp -d)"
tar xzf "$SRC_TGZ" -C "$EXTRACT_DIR" --strip-components=1
# Code aktualisieren, venv + Daten bleiben erhalten
find "$APP_DIR" -mindepth 1 -maxdepth 1 ! -name venv -exec rm -rf {} +
cp -a "$EXTRACT_DIR"/. "$APP_DIR"/
rm -rf "$EXTRACT_DIR"

if [[ ! -x "$APP_DIR/venv/bin/python" ]]; then
  if command -v uv >/dev/null 2>&1; then
    uv venv --python 3.12 "$APP_DIR/venv" >/dev/null
  else
    python3 -m venv "$APP_DIR/venv"
  fi
fi
if [[ -x "$APP_DIR/venv/bin/pip" ]]; then
  "$APP_DIR/venv/bin/pip" install -q --upgrade pip
  "$APP_DIR/venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
elif command -v uv >/dev/null 2>&1; then
  uv pip install -q --python "$APP_DIR/venv/bin/python" -r "$APP_DIR/requirements.txt"
else
  "$APP_DIR/venv/bin/python" -m pip install -q -r "$APP_DIR/requirements.txt"
fi

# Config: nur beim Erststart anlegen (Update überschreibt sie nie)
if [[ ! -f "$DATA_DIR/config.json" ]]; then
  REISERADAR_DATA_DIR="$DATA_DIR" PYTHONPATH="$APP_DIR" "$APP_DIR/venv/bin/python" -c \
    "from app.config import DEFAULT_CONFIG, save_config; save_config(DEFAULT_CONFIG)"
  echo "config.json (Defaults) angelegt"
fi

# Env-Datei: Secrets. Beim Update nur überschreiben, was übergeben wurde.
mkdir -p "$(dirname "$ENV_FILE")"
touch "$ENV_FILE"; chmod 640 "$ENV_FILE" || true
write_kv() {
  local key="$1" val="$2"
  [[ -z "$val" ]] && return 0
  grep -v "^${key}=" "$ENV_FILE" > "${ENV_FILE}.tmp" || true
  mv "${ENV_FILE}.tmp" "$ENV_FILE"
  printf '%s=%s\n' "$key" "$val" >> "$ENV_FILE"
}
write_kv REISERADAR_PORT "$PORT"
write_kv REISERADAR_DEMO_MODE "${REISERADAR_DEMO_MODE:-}"
write_kv DATAFORSEO_LOGIN "${DATAFORSEO_LOGIN:-}"
write_kv DATAFORSEO_PASSWORD "${DATAFORSEO_PASSWORD:-}"
write_kv TREG_TOKEN "${TREG_TOKEN:-}"
write_kv SERPAPI_KEY "${SERPAPI_KEY:-}"
write_kv TELEGRAM_BOT_TOKEN "${TELEGRAM_BOT_TOKEN:-}"
write_kv TELEGRAM_CHAT_ID "${TELEGRAM_CHAT_ID:-}"
write_kv REISERADAR_API_TOKEN "${REISERADAR_API_TOKEN:-}"
chmod 600 "$ENV_FILE" || true

cat > "$UNIT_FILE" <<UNIT
[Unit]
Description=ReiseRadar – taeglicher Hotel-Deal-Radar
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$SERVICE_USER
WorkingDirectory=$APP_DIR
Environment=PYTHONPATH=$APP_DIR
Environment=REISERADAR_DATA_DIR=$DATA_DIR
EnvironmentFile=$ENV_FILE
ExecStart=$APP_DIR/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port $PORT
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ReadWritePaths=$DATA_DIR

[Install]
WantedBy=multi-user.target
UNIT

chown -R "$SERVICE_USER":"$SERVICE_USER" "$APP_DIR" "$DATA_DIR" 2>/dev/null || true

systemctl daemon-reload
if [[ "$MODE" == "update" ]]; then
  systemctl restart reiseradar
else
  systemctl enable --now reiseradar
fi

# Health-Warte (max ~60 s)
for i in $(seq 1 30); do
  if curl -fsS --max-time 4 "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    echo "REISERADAR_HEALTH_OK"
    exit 0
  fi
  sleep 2
done
echo "FEHLER: Health-Check auf Port $PORT nach 60 s weiterhin fehlgeschlagen" >&2
journalctl -u reiseradar -e --no-pager 2>/dev/null | tail -40 >&2 || true
exit 1
INNER
}

install_or_update() {
  header "ReiseRadar ${MODE} (CT $CT_ID)"
  local src_tgz; src_tgz=$(source_tarball)
  write_inner_script

  if [[ "$MODE" == "install" ]]; then
    local tmpl storage net0
    tmpl=$(template_name)
    storage=$(detect_storage)
    info "Storage: $storage · Template: $tmpl"
    net0="name=eth0,bridge=$CT_BRIDGE,ip=$CT_IP"
    [[ -n "$CT_GATEWAY" ]] && net0="$net0,gw=$CT_GATEWAY"
    # ACHTUNG: ostemplate ist POSITIONAL (pct create <vmid> <ostemplate>),
    # es gibt kein --template-Flag (sonst: "400 not enough arguments").
    pct create "$CT_ID" "local:vztmpl/$tmpl" \
      --hostname "$CT_HOSTNAME" \
      --cores "$CT_CORES" --memory "$CT_MEMORY" --swap "$CT_SWAP" \
      --rootfs "${storage}:${CT_ROOTFS}" --net0 "$net0" \
      --unprivileged 1 --features keyctl=1 --onboot 1 --start 1
    # Exit-0-Täuschung: --start kann fehlschlagen, ohne Fehler zu melden.
    if ! ct_is_running "$CT_ID"; then
      warn "Container $CT_ID läuft nicht – versuche pct start …"
      pct start "$CT_ID" || true
      sleep 2
      ct_is_running "$CT_ID" || die "Container $CT_ID startet nicht (Architektur/Template prüfen: pct start $CT_ID)"
    fi
    ok "Container $CT_ID erstellt und gestartet"
  else
    ct_is_running "$CT_ID" || { info "Starte Container $CT_ID …"; pct start "$CT_ID" || true; }
  fi

  CT_IP_ADDR=$(wait_for_ct_ip "$CT_ID")
  info "Container-IP: $CT_IP_ADDR"

  pct push "$CT_ID" "$src_tgz" /tmp/reiseradar-src.tgz
  pct push "$CT_ID" "$TMP_DIR/setup-inner.sh" /root/setup-inner.sh
  info "Installiere im Container (kann 1–3 Min. dauern) …"
  pct exec "$CT_ID" -- env \
    MODE="$MODE" APP_DIR="$APP_DIR" DATA_DIR="$DATA_DIR" CONF_DIR="$CONF_DIR" \
    UNIT_FILE="$UNIT_FILE" SERVICE_USER="$SERVICE_USER" PORT="$PORT" \
    REISERADAR_DEMO_MODE="$DEMO_MODE" \
    DATAFORSEO_LOGIN="$DATAFORSEO_LOGIN" DATAFORSEO_PASSWORD="$DATAFORSEO_PASSWORD" \
    TREG_TOKEN="$TREG_TOKEN" SERPAPI_KEY="$SERPAPI_KEY" \
    TELEGRAM_BOT_TOKEN="$TELEGRAM_BOT_TOKEN" TELEGRAM_CHAT_ID="$TELEGRAM_CHAT_ID" \
    REISERADAR_API_TOKEN="$REISERADAR_API_TOKEN" \
    bash /root/setup-inner.sh

  ok "ReiseRadar läuft: http://${CT_IP_ADDR}:${PORT}"
  echo ""
  echo "  Dashboard : http://${CT_IP_ADDR}:${PORT}"
  echo "  Status    : pct exec $CT_ID -- systemctl status reiseradar"
  echo "  Logs      : pct exec $CT_ID -- journalctl -u reiseradar -f"
  echo "  Config    : pct exec $CT_ID -- nano $DATA_DIR/config.json"
  echo "  Secrets   : pct exec $CT_ID -- nano $CONF_DIR/reiseradar.env  (danach: systemctl restart reiseradar)"
  echo "  Update    : $ONE_LINER --update"
  echo "  Installer-Log: $LOG_FILE"
}

do_status() {
  header "ReiseRadar Status"
  [[ -n "$CT_ID" ]] || die "Kein Container gefunden (Hostname $CT_HOSTNAME)"
  pct status "$CT_ID" || true
  if ct_is_running "$CT_ID"; then
    info "Service: $(pct exec "$CT_ID" -- systemctl is-active reiseradar 2>/dev/null || echo unbekannt)"
    pct exec "$CT_ID" -- curl -fsS --max-time 5 "http://127.0.0.1:${PORT}/api/health" 2>/dev/null || \
      warn "Health-Endpunkt nicht erreichbar auf Port $PORT"
    echo ""
    local ip; ip=$(pct exec "$CT_ID" -- hostname -I 2>/dev/null | awk '{print $1}')
    [[ -n "$ip" ]] && echo "  Dashboard: http://${ip}:${PORT}"
  fi
}

do_uninstall() {
  header "ReiseRadar Deinstallation"
  [[ -n "$CT_ID" ]] || die "Kein Container gefunden (Hostname $CT_HOSTNAME)"
  if [[ "${ASSUME_YES:-false}" != "true" ]]; then
    read -r -p "Container $CT_ID ($CT_HOSTNAME) wirklich löschen? [y/N] " ans
    [[ "$ans" =~ ^[Yy] ]] || { info "Abbruch."; exit 0; }
  fi
  pct stop "$CT_ID" 2>/dev/null || true
  pct destroy "$CT_ID"
  ok "Container $CT_ID gelöscht."
}

# ── Hauptablauf ─────────────────────────────────────────────────────────────
echo -e "${CYAN}${BOLD}🌙 ReiseRadar – Installer v${INSTALLER_VERSION}${NC}"
check_root
check_commands
TMP_DIR=$(mktemp -d)

if [[ -z "$CT_ID" ]]; then
  CT_ID=$(find_ct_by_hostname || true)
fi

case "$MODE" in
  install)
    EXISTING_ID=$(find_ct_by_hostname || true)
    if [[ -z "$EXISTING_ID" && -n "$CT_ID" ]] && pct status "$CT_ID" >/dev/null 2>&1; then
      EXISTING_ID="$CT_ID"
    fi
    if [[ -n "$EXISTING_ID" ]]; then
      warn "Es existiert bereits ein Container '$CT_HOSTNAME' (ID $EXISTING_ID)."
      warn "Für Update:  $ONE_LINER --update"
      die "Abbruch, um ein versehentliches Überschreiben zu vermeiden. Mit --id <andere ID> einen zweiten CT anlegen."
    fi
    [[ -n "$CT_ID" ]] || CT_ID=$(next_id)
    install_or_update
    ;;
  update)
    [[ -n "$CT_ID" ]] || die "Kein bestehender Container '$CT_HOSTNAME' gefunden."
    install_or_update
    ;;
  status) do_status ;;
  uninstall) do_uninstall ;;
  *) die "Unbekannter Modus: $MODE" ;;
esac
