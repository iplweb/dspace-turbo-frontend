#!/usr/bin/env bash
# Stanowisko do parytetu i pomiarów: atrapy REST-u, Turbo sam, Turbo za
# silnikiem i silnik. PID-y i logi w $KATALOG.
#
#   silnik-rust/stanowisko.sh atrapy
#   silnik-rust/stanowisko.sh python-sam  <TURBO_CACHE_URL> <workery>   # :8352
#   silnik-rust/stanowisko.sh python-za   <TURBO_CACHE_URL> <workery>   # :8351
#   silnik-rust/stanowisko.sh silnik      <TURBO_CACHE_URL>             # :8350 → :8351
#   silnik-rust/stanowisko.sh stop [nazwa]
set -euo pipefail
cd "$(dirname "$0")/.."
KATALOG=${KATALOG:-/tmp/claude-1000/s/116220275854/scratchpad/silnik-rust}
mkdir -p "$KATALOG"
REST_PRAWDZIWY=${REST_PRAWDZIWY:-http://localhost:8088/server}
set -a; . ./.env; set +a

czekaj() {  # czekaj <port>
    for _ in $(seq 100); do
        if curl -s -o /dev/null "http://127.0.0.1:$1/"; then return 0; fi
        sleep 0.2
    done
    echo "port $1 nie odpowiada" >&2; return 1
}

start() {  # start <nazwa> <port> <polecenie...>
    local nazwa=$1 port=$2; shift 2
    if [ -f "$KATALOG/$nazwa.pid" ] && kill -0 "$(cat "$KATALOG/$nazwa.pid")" 2>/dev/null; then
        echo "$nazwa już działa"; return 0
    fi
    setsid "$@" >"$KATALOG/$nazwa.log" 2>&1 &
    echo $! >"$KATALOG/$nazwa.pid"
    czekaj "$port"
    echo "$nazwa :$port pid $(cat "$KATALOG/$nazwa.pid")"
}

gunicorn() {  # gunicorn <nazwa> <port> <cache> <workery> <atrapa> <ufaj_xff>
    TURBO_CACHE_URL=$3 DSPACE_REST_URL=http://127.0.0.1:$5/server \
        TURBO_UFAJ_X_FORWARDED_FOR=$6 TURBO_LOG_LEVEL=WARNING \
        start "$1" "$2" .venv/bin/gunicorn turbo_site.wsgi -w "$4" -b "127.0.0.1:$2" \
        --log-level warning
}

stop() {
    for plik in "$KATALOG"/${1:-*}.pid; do
        [ -f "$plik" ] || continue
        pid=$(cat "$plik")
        # setsid: cała grupa procesów (gunicorn z workerami).
        kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
        rm -f "$plik"
        echo "zatrzymany $(basename "$plik" .pid)"
    done
}

case $1 in
    atrapy)
        start atrapa-sam 8362 .venv/bin/python -I silnik-rust/parytet/rest_atrapa.py 8362 "$REST_PRAWDZIWY"
        start atrapa-za 8363 .venv/bin/python -I silnik-rust/parytet/rest_atrapa.py 8363 "$REST_PRAWDZIWY"
        ;;
    python-sam) gunicorn python-sam 8352 "$2" "$3" 8362 0 ;;
    python-za) gunicorn python-za 8351 "$2" "$3" 8363 1 ;;
    silnik)
        TURBO_CACHE_URL=$2 DSPACE_REST_URL=http://127.0.0.1:8363/server \
            TURBO_SILNIK_ADRES=127.0.0.1:8350 TURBO_SILNIK_PYTHON=http://127.0.0.1:8351 \
            start silnik 8350 silnik-rust/target/release/turbo-silnik
        ;;
    stop) stop "${2:-}" ;;
    *) echo "nieznane polecenie $1" >&2; exit 2 ;;
esac
