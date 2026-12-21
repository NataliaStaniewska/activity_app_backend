#!/bin/bash
# Uruchom z katalogu activity_app_backend. Tylko dane syntetyczne.
set -euo pipefail
umask 077
case "${1:-}" in ""|--check) ;; *) exit 2 ;; esac
test -x .venv/bin/python && test -d ../activity_app/lib || exit 1
py="$PWD/.venv/bin/python"
work=$(mktemp -d /private/tmp/activity-defense.XXXXXXXX)
echo "Katalog roboczy: $work"
mkdir "$work/backend" "$work/mobile"
git archive HEAD | tar -xf - -C "$work/backend"
git -C ../activity_app archive HEAD | tar -xf - -C "$work/mobile"
cd "$work/backend"
test ! -f .env
unset PRIVACY_CONFIG SUPPORT_EMAIL GOOGLE_OAUTH_CLIENT_ID GOOGLE_OAUTH_CLIENT_SECRET GOOGLE_OAUTH_REDIRECT_URI RESEND_API_KEY
export APP_ENV=demo PRIVACY_MODE=synthetic PYTHON_DOTENV_DISABLED=1
export POSTGRES_PASSWORD="$(openssl rand -hex 24)"
test "${#POSTGRES_PASSWORD}" = 48
pg=$(docker run --pull=never -d --rm --tmpfs /var/lib/postgresql/data:rw,size=512m -p 127.0.0.1::5432 -e POSTGRES_PASSWORD -e POSTGRES_DB=activity_defense postgres:16)
cleanup() {
  if [ -n "${server:-}" ]; then kill "$server" 2>/dev/null || true; fi
  if [ -n "${sim:-}" ]; then xcrun simctl shutdown "$sim" || true; fi
  if [ -n "${mail:-}" ]; then docker stop "$mail" >/dev/null || true; fi
  docker stop "$pg" >/dev/null || true
}
trap cleanup EXIT
mail=$(docker run --pull=never -d --rm -p 127.0.0.1::1025 -p 127.0.0.1::8025 axllent/mailpit:latest)
binding=$(docker port "$pg" 5432/tcp)
port=${binding##*:}
test "$binding" = "127.0.0.1:$port" && test "$port" -gt 1024 && test "$port" != 5432 || exit 1
export DATABASE_URL="postgresql+psycopg://postgres:$POSTGRES_PASSWORD@127.0.0.1:$port/activity_defense"
unset POSTGRES_PASSWORD
export MAIL_PROVIDER=mailpit MAILPIT_SMTP_HOST=127.0.0.1
export MAILPIT_SMTP_PORT="$(docker port "$mail" 1025/tcp | cut -d: -f2)"
export DEMO_MAIL="http://$(docker port "$mail" 8025/tcp)"
export AUTH_RECOVERY_KEY="$("$py" -c 'from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())')"
api_port=$("$py" -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
export ACCOUNT_LINK_ORIGIN="http://127.0.0.1:$api_port"
for i in {1..30}; do docker exec "$pg" pg_isready -qh 127.0.0.1 -U postgres -d activity_defense && break; sleep 1; done
docker exec "$pg" pg_isready -qh 127.0.0.1 -U postgres -d activity_defense
"$py" -m alembic upgrade 20261220_16
"$py" -m scripts.import_catalog
"$py" -m uvicorn app.main:app --host 127.0.0.1 --port "$api_port" --no-proxy-headers > "$work/api.log" 2>&1 &
server=$!
for i in {1..30}; do grep -q "Uvicorn running on $ACCOUNT_LINK_ORIGIN " "$work/api.log" && break; sleep 1; done
kill -0 "$server"
grep -q "Uvicorn running on $ACCOUNT_LINK_ORIGIN " "$work/api.log"
"$py" - "$@" <<'PY'
import os, httpx, secrets, time, sys
from datetime import datetime, timezone, timedelta
api = httpx.Client(base_url=os.environ["ACCOUNT_LINK_ORIGIN"], trust_env=False)
mail = httpx.Client(base_url=os.environ["DEMO_MAIL"], trust_env=False)
assert api.get("/auth/privacy").json()["approved"] is False
credentials = dict(email="demo@example.com", password="Demo-"+secrets.token_hex(6)+"!")
assert api.post("/auth/register",json=credentials).status_code == 202
for _ in range(50):
    messages = mail.get("/api/v1/messages").raise_for_status().json()["messages"]
    if messages:
        break
    time.sleep(.2)
msg = mail.get("/api/v1/message/"+messages[0]["ID"]).raise_for_status().json()
assert msg["To"][0]["Address"] == credentials["email"]
api.post("/auth/email/action/verify",data={"token":msg["Text"].split("#")[1].split()[0]}).raise_for_status()
token = api.post("/auth/login",json=credentials).raise_for_status().json()["access_token"]
api.headers["Authorization"] = "Bearer "+token
assert len(api.get("/catalog/activities").raise_for_status().json()) == 168
for i in range(6):
    item = dict(activityName=["Marsz testowy","Bieg testowy"][i%2],
                date=(datetime.now(timezone.utc)-timedelta(hours=i+1)).isoformat(),
                categories=["physical_activity"],locationType="outdoor",companyType="alone",
                moodBefore=2,moodAfter=4,rating=5,emotions=["radość"])
    api.post("/activities",json=item).raise_for_status()
stats = api.get("/statistics").raise_for_status().json()
assert stats["totalEntries"] == 6 and stats["meanMoodChange"]["mean"] == 2
assert stats["patterns"][0]["evidence"] == "6 z 6 pełnych pomiarów"
print("OK · 168 aktywności, 6 wpisów, średnia zmiana +2, 6/6 pomiarów")
if "--check" not in sys.argv:
    print("Jednorazowe konto demonstracyjne",credentials["email"],credentials["password"])
    print("Mailpit",os.environ["DEMO_MAIL"])
PY
unset DATABASE_URL AUTH_RECOVERY_KEY
cd "$work/mobile"
flutter pub get --offline
if [ "${1:-}" = --check ]; then exit 0; fi
sim=$(xcrun simctl create "Activity Obrona" com.apple.CoreSimulator.SimDeviceType.iPhone-17-Pro com.apple.CoreSimulator.SimRuntime.iOS-26-2)
xcrun simctl boot "$sim"
xcrun simctl bootstatus "$sim" -b
hub="$(xcode-select -p)/../Applications/DeviceHub.app"
if [ -d "$hub" ]; then
  open -a "$hub" "devices://device/open?id=$sim"
else
  open -a Simulator --args -CurrentDeviceUDID "$sim"
fi
flutter run --no-pub -d "$sim" --dart-define=SYNTHETIC_DEMO=true --dart-define=API_BASE_URL="$ACCOUNT_LINK_ORIGIN"
