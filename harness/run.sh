#!/usr/bin/env bash
# =============================================================================
#  🧪 ReiseRadar-Proxmox – Mock-Harness
#  Testet install/reiseradar.sh gegen eine gemockte Proxmox-Umgebung:
#   - pct/pvesh/pveam/pvesm auf dem HOST gemockt (Fakebin, Call-Log)
#   - pct push kopiert echt in eine Mock-Root; pct exec führt das
#     Inner-Script ECHT aus (Pfade per Env auf die Mock-Root umgebogen),
#     mit gemocktem apt-get/useradd/systemctl/curl.
#   - Geprüft: Create-Parameter, Unit-Datei, Config-Erhalt beim Update,
#     Env-Datei, venv, Status/Uninstall, Root-Guard, Existiert-Guard.
#  Usage: bash harness/run.sh   (Exit 0 = alle Cases grün)
# =============================================================================
set -u
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(dirname "$HERE")
SCRIPT="$ROOT/install/reiseradar.sh"
[[ -f "$SCRIPT" ]] || { echo "✘ Installer nicht gefunden: $SCRIPT"; exit 1; }

MK=$(mktemp -d /tmp/reiseradar-harness.XXXXXX)
KEEP="${HARNESS_KEEP:-0}"
cleanup() {
  if [[ "$KEEP" == "1" ]]; then echo "(Behalten: $MK)"; else rm -rf "$MK"; fi
}
trap cleanup EXIT

STATE="$MK/state"; HOSTBIN="$MK/bin-host"; INNERBIN="$MK/bin-inner"
MOCKROOT="$MK/mockroot"; CASES="$MK/cases"
mkdir -p "$STATE" "$HOSTBIN" "$INNERBIN" "$MOCKROOT" "$CASES"
export MOCK_STATE="$STATE" MOCKROOT INNERBIN
CT_IP="10.120.5.42"; echo "$CT_IP" > "$STATE/ct_ip"
command -v uv >/dev/null 2>&1 && ln -sf "$(command -v uv)" "$INNERBIN/uv" || true

PASSED=0; FAILED=0; CUR_NAME=""; CUR_DIR=""; N=0
pass() { PASSED=$((PASSED+1)); echo "  ✔ $CUR_NAME – $1"; }
fail() { FAILED=$((FAILED+1)); echo "  ✘ $CUR_NAME – $1"; [[ -n "${2:-}" ]] && echo "      ↳ $2"; }
t() { N=$((N+1)); CUR_NAME="$1"; CUR_DIR=$(mktemp -d "$CASES/case.$(printf %02d $N).XXXXXX"); }
assert_exit() { if [[ "$2" == "$1" ]]; then pass "exit=$2"; else fail "exit=$2, erwartet $1" "$(tail -n 5 "$CUR_DIR/out.log")"; fi; }
assert_out() { if grep -qF -- "$1" "$CUR_DIR/out.log" 2>/dev/null; then pass "Ausgabe: $1"; else fail "Ausgabe fehlt: $1" "$(tail -n 5 "$CUR_DIR/out.log")"; fi; }
assert_file() { if [[ -f "$1" ]]; then pass "Datei: ${1#$MOCKROOT}"; else fail "Datei fehlt: ${1#$MOCKROOT}"; fi; }
assert_file_contains() { if grep -qF -- "$2" "$1" 2>/dev/null; then pass "${1#$MOCKROOT} enthält: $2"; else fail "${1#$MOCKROOT} ohne: $2"; fi; }
assert_calls() { if grep -qF -- "$1" "$STATE/calls.log" 2>/dev/null; then pass "Call: $1"; else fail "Call fehlt: $1"; fi; }
assert_file_content() { if grep -qF -- "$2" "$1" 2>/dev/null; then pass "$3"; else fail "$3 (fehlt: $2 in $1)"; fi; }

reset_state() {
  printf 'VMID Status Lock Name\n' > "$STATE/ct_list"
  echo "240" > "$STATE/nextid"
  : > "$STATE/calls.log"
  rm -rf "$MOCKROOT"; mkdir -p "$MOCKROOT"
  rm -f "$STATE/user_created" "$STATE/service_active"
}
reset_calls() { : > "$STATE/calls.log"; }

# ── Host-Mocks ──────────────────────────────────────────────────────────────
cat > "$HOSTBIN/id" <<'MOCK'
#!/usr/bin/env bash
if [[ " $* " == *" -u "* && -n "${REISERADAR_FAKE_UID:-}" ]]; then echo "$REISERADAR_FAKE_UID"; exit 0; fi
exec /usr/bin/id "$@"
MOCK

cat > "$HOSTBIN/pvesh" <<'MOCK'
#!/usr/bin/env bash
echo "pvesh $*" >> "$MOCK_STATE/calls.log"
if [[ "$*" == *"/cluster/nextid"* ]]; then cat "$MOCK_STATE/nextid"; exit 0; fi
exit 0
MOCK

cat > "$HOSTBIN/pvesm" <<'MOCK'
#!/usr/bin/env bash
echo "pvesm $*" >> "$MOCK_STATE/calls.log"
cat <<'ROWS'
Storage Type Status Total Used Available %
data lvmthin active 1000000 100 999900 1
local-lvm lvmthin active 800000 100 799900 1
local dir active 500000 100 499900 1
ROWS
MOCK

cat > "$HOSTBIN/pveam" <<'MOCK'
#!/usr/bin/env bash
echo "pveam $*" >> "$MOCK_STATE/calls.log"
case "$1" in
  available) echo "system debian-12-standard_12.7-1_amd64.tar.zst" ;;
  list) echo "local:vztmpl/debian-12-standard_12.7-1_amd64.tar.zst" ;;
esac
exit 0
MOCK

cat > "$HOSTBIN/pct" <<'MOCK'
#!/usr/bin/env bash
echo "pct $*" >> "$MOCK_STATE/calls.log"
cmd="${1:-}"; [[ $# -gt 0 ]] && shift
ctfile="$MOCK_STATE/ct_list"
case "$cmd" in
  list) cat "$ctfile" ;;
  create)
    id="$1"; ostemplate="${2:-}"
    # Echtes pct: ostemplate ist POSITIONALE Pflicht – sonst "400 not enough arguments"
    if [[ -z "$ostemplate" || "$ostemplate" == --* ]]; then
      echo "400 not enough arguments" >&2
      echo "pct create <vmid> <ostemplate> [OPTIONS]" >&2
      exit 255
    fi
    host=""
    while [[ $# -gt 0 ]]; do
      if [[ "$1" == "--hostname" ]]; then host="${2:-}"; fi
      shift
    done
    echo "$id running $host" >> "$ctfile"
    ;;
  status)
    id="$1"
    line=$(awk -v i="$id" '$1==i' "$ctfile")
    [[ -n "$line" ]] || exit 1
    st=$(echo "$line" | awk '{print $2}')
    [[ "$st" == "running" ]] && echo "status: running" || echo "status: stopped"
    ;;
  start|stop)
    id="$1"; new="running"; [[ "$cmd" == "stop" ]] && new="stopped"
    awk -v i="$id" -v s="$new" '$1==i {$2=s} {print}' "$ctfile" > "$ctfile.tmp" && mv "$ctfile.tmp" "$ctfile"
    ;;
  destroy)
    id="$1"
    awk -v i="$id" '$1!=i' "$ctfile" > "$ctfile.tmp" && mv "$ctfile.tmp" "$ctfile"
    ;;
  push)
    id="$1"; src="$2"; dst="$3"
    mkdir -p "$MOCKROOT$(dirname "$dst")"
    cp "$src" "$MOCKROOT$dst"
    ;;
  exec)
    id="$1"; shift
    [[ "${1:-}" == "--" ]] && shift
    if [[ "${1:-}" == "hostname" ]]; then cat "$MOCK_STATE/ct_ip"; exit 0; fi
    if [[ "${1:-}" == "systemctl" ]]; then echo "active"; exit 0; fi
    if [[ "${1:-}" == "curl" ]]; then echo '{"status":"ok"}'; exit 0; fi
    if [[ "${1:-}" == "env" ]]; then
      shift
      envs=()
      while [[ "${1:-}" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; do envs+=("$1"); shift; done
      # letztes Argument: /root/setup-inner.sh -> in Mock-Root auflösen
      scriptpath="$MOCKROOT/${*: -1}"
      env -i PATH="$INNERBIN:/usr/bin:/bin" HOME="$HOME" MOCK_STATE="$MOCK_STATE" MOCKROOT="$MOCKROOT" \
        UV_CACHE_DIR="$MOCK_STATE/uv-cache" \
        "${envs[@]}" \
        APP_DIR="$MOCKROOT/opt/reiseradar" DATA_DIR="$MOCKROOT/var/lib/reiseradar" \
        CONF_DIR="$MOCKROOT/etc/reiseradar" UNIT_FILE="$MOCKROOT/etc/systemd/system/reiseradar.service" \
        SRC_TGZ="$MOCKROOT/tmp/reiseradar-src.tgz" \
        bash "$scriptpath"
      exit $?
    fi
    echo "pct-mock: exec nicht unterstützt: $*" >&2; exit 1
    ;;
  *) echo "pct-mock: unbekannt: $cmd" >&2; exit 1 ;;
esac
exit 0
MOCK

# ── Inner-Mocks (im CT) ─────────────────────────────────────────────────────
cat > "$INNERBIN/apt-get" <<'MOCK'
#!/usr/bin/env bash
echo "apt-get $*" >> "$MOCK_STATE/calls.log"; exit 0
MOCK
cat > "$INNERBIN/useradd" <<'MOCK'
#!/usr/bin/env bash
echo "useradd $*" >> "$MOCK_STATE/calls.log"; touch "$MOCK_STATE/user_created"; exit 0
MOCK
cat > "$INNERBIN/id" <<'MOCK'
#!/usr/bin/env bash
if [[ "${1:-}" == "reiseradar" && ! -f "$MOCK_STATE/user_created" ]]; then exit 1; fi
exec /usr/bin/id "$@"
MOCK
cat > "$INNERBIN/systemctl" <<'MOCK'
#!/usr/bin/env bash
echo "systemctl $*" >> "$MOCK_STATE/calls.log"
if [[ "$*" == *"enable"* ]]; then
  mkdir -p "$(dirname "${UNIT_FILE:-/etc/systemd/system/reiseradar.service}")/multi-user.target.wants"
  ln -sf "${UNIT_FILE:-/etc/systemd/system/reiseradar.service}" \
    "$(dirname "${UNIT_FILE:-/etc/systemd/system/reiseradar.service}")/multi-user.target.wants/reiseradar.service" || true
  echo active > "$MOCK_STATE/service_active"
fi
exit 0
MOCK
cat > "$INNERBIN/curl" <<'MOCK'
#!/usr/bin/env bash
echo "curl $*" >> "$MOCK_STATE/calls.log"
if [[ "$*" == *"/api/health"* ]]; then echo '{"status":"ok"}'; exit 0; fi
exec /usr/bin/curl "$@"
MOCK
chmod +x "$HOSTBIN"/* "$INNERBIN"/*

RUN_ENV_EXTRA=()
run_installer() {
  local extra=()
  if [[ ${#RUN_ENV_EXTRA[@]} -gt 0 ]]; then extra=("${RUN_ENV_EXTRA[@]}"); fi
  env -i PATH="$HOSTBIN:/usr/bin:/bin" HOME="$HOME" MOCK_STATE="$STATE" MOCKROOT="$MOCKROOT" INNERBIN="$INNERBIN" \
    LOCAL_SRC_DIR="$ROOT" REISERADAR_ALLOW_NONROOT=1 "${extra[@]}" \
    bash "$SCRIPT" "$@" > "$CUR_DIR/out.log" 2>&1
  return $?
}
UNIT="$MOCKROOT/etc/systemd/system/reiseradar.service"
CFGJ="$MOCKROOT/var/lib/reiseradar/config.json"
ENVF="$MOCKROOT/etc/reiseradar/reiseradar.env"

# ── Case 1: Frische Installation ────────────────────────────────────────────
t "Frische Installation (Auto-ID, Default-Port)"
reset_state
run_installer; rc=$?
assert_exit 0 "$rc"
assert_out "ReiseRadar läuft: http://10.120.5.42:8795"
assert_out "REISERADAR_HEALTH_OK"
assert_calls "pct create 240"
assert_calls "local:vztmpl/debian-12-standard_12.7-1_amd64.tar.zst"
assert_calls "--hostname reiseradar"
assert_calls "--unprivileged 1"
assert_calls "data:8"
assert_calls "pct push 240"
assert_file "$UNIT"
assert_file_contains "$UNIT" "ExecStart=$MOCKROOT/opt/reiseradar/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8795"
assert_file_contains "$UNIT" "User=reiseradar"
assert_file "$CFGJ"
assert_file "$ENVF"
assert_file_contains "$ENVF" "REISERADAR_PORT=8795"
if [[ -x "$MOCKROOT/opt/reiseradar/venv/bin/python" ]]; then pass "venv angelegt"; else fail "venv fehlt"; fi
if [[ -L "$MOCKROOT/etc/systemd/system/multi-user.target.wants/reiseradar.service" ]]; then pass "Service enabled (Symlink)"; else fail "Service nicht enabled"; fi

# ── Case 2: Explizite ID/Hostname/Port ──────────────────────────────────────
t "Explizite --id 299 --port 8801"
reset_state
run_installer --id 299 --hostname reiseradar2 --port 8801; rc=$?
assert_exit 0 "$rc"
assert_calls "pct create 299"
assert_out "ReiseRadar läuft: http://10.120.5.42:8801"
assert_file_contains "$UNIT" "--port 8801"

# ── Case 3: Status ──────────────────────────────────────────────────────────
t "--status auf installiertem CT"
reset_calls
run_installer --hostname reiseradar2 --port 8801 --status; rc=$?
assert_exit 0 "$rc"
assert_out '"status":"ok"'
assert_out "http://10.120.5.42:8801"

# ── Case 4: Update erhält Config ────────────────────────────────────────────
t "--update erhält config.json"
reset_calls
python3 -c "
import json,sys
p='$CFGJ'; d=json.load(open(p)); d['stay_nights']=5; json.dump(d, open(p,'w'), indent=2)"
run_installer --hostname reiseradar2 --port 8801 --update; rc=$?
assert_exit 0 "$rc"
assert_file_content "$CFGJ" '"stay_nights": 5' "config.json unverändert (stay_nights=5)"
assert_calls "pct push 299"

# ── Case 5: Uninstall ───────────────────────────────────────────────────────
t "--uninstall --yes löscht CT"
reset_calls
run_installer --hostname reiseradar2 --uninstall --yes; rc=$?
assert_exit 0 "$rc"
assert_calls "pct destroy 299"
assert_out "Container 299 gelöscht"

# ── Case 6: Non-Root-Guard ──────────────────────────────────────────────────
t "Non-Root wird abgelehnt"
reset_state
RUN_ENV_EXTRA=("REISERADAR_FAKE_UID=1000" "REISERADAR_ALLOW_NONROOT=0")
run_installer; rc=$?
RUN_ENV_EXTRA=()
if [[ "$rc" != "0" ]]; then pass "exit=$rc (verweigert)"; else fail "exit=0 trotz Non-Root"; fi
assert_out "als root"

# ── Case 7: Existiert-Guard ─────────────────────────────────────────────────
t "Bereits vorhandener Hostname wird abgelehnt"
reset_state
echo "240 running reiseradar" >> "$STATE/ct_list"
run_installer; rc=$?
if [[ "$rc" != "0" ]]; then pass "exit=$rc (verweigert)"; else fail "exit=0 trotz Existiert-Guard"; fi
assert_out "existiert bereits"

echo ""
echo "════════════════════════════════════════"
echo " Ergebnis: $PASSED bestanden, $FAILED fehlgeschlagen"
[[ "$FAILED" == "0" ]]
