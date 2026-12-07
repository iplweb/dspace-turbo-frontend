#!/usr/bin/env bash
# Wszystkie pomiary silnika po kolei (README: Pomiary). Wyniki: wyniki/ab.tsv,
# wyniki/rss.tsv; robot — wspólny plik bliźniaków (Go/Rust/Python).
#
# Każda para konfiguracji (Turbo samo i silnik + Turbo) idzie pod jedną
# wspólną blokadą: czekanie na cichą maszynę i na wolne połączenia z bazą
# (max_connections dzielą wszystkie sesje), start serwerów, pomiary, stop.
# Liczba workerów gunicorna: nproc, chyba że baza ma mniej wolnych połączeń
# — wtedy tyle, ile się zmieści (ta sama dla obu stron pary, w etykiecie).
#
#   silnik-rust/pomiar/pomiar.sh [ab|robot|wszystko]
set -euo pipefail
cd "$(dirname "$0")/../.."
export LC_ALL=C
S=silnik-rust/stanowisko.sh
W=silnik-rust/pomiar/wyniki
mkdir -p "$W"
TSV=$W/ab.tsv
[ -f "$TSV" ] || printf 'etykieta\turl\tc\tn\treq_s\tp50_ms\tp95_ms\tp99_ms\tbajty\tbledy\tuwagi\n' > "$TSV"
[ -f "$W/rss.tsv" ] || printf 'proces\tetykieta\trss_mb\tszczyt_mb\n' > "$W/rss.tsv"
REDIS=redis://127.0.0.1:8360/0
MC=memcached://127.0.0.1:8361
STRONA=/entities/publication/0157eef4-2dc8-4ddd-8124-94cdabc15f6e
ZESTAW=/signposting/linksets/0157eef4-2dc8-4ddd-8124-94cdabc15f6e/json
export KATALOG=${KATALOG:-${TMPDIR:-/tmp}/silnik-rust}
# Adresy dla bench/robot.py (adresy.txt) i jego wyniki (wyniki.tsv).
ROBOT=${ROBOT:-$KATALOG/robot}
FLUSH_REDIS="docker exec silnik-rust-redis redis-cli FLUSHALL >/dev/null"
# Blokada wspólna z innymi pomiarami na tej maszynie (ab.sh, inne sesje).
export BLOKADA=${BLOKADA:-${TMPDIR:-/tmp}/pomiar.lock}
# Silnik: mała pula bazy (zapytania po 0,2 ms), żeby zostawić połączenia Pythonowi.
export TURBO_SILNIK_POLACZENIA=4

set -a; . ./.env; set +a

cisza() {
    until LC_ALL=C awk -v n="$(nproc)" '{exit !($1 < n/4)}' /proc/loadavg; do sleep 15; done
    for _ in $(seq 40); do
        # Dokładne nazwy: inne procesy z „pytest” w argumentach (np. --slice=pytest.slice) się nie liczą.
    { pgrep -x ab >/dev/null || pgrep -f '(^|/)(pytest|py\.test)( |$)|-m pytest' >/dev/null; } || break
        sleep 15
    done
}

CHCE=$(( $(nproc) + TURBO_SILNIK_POLACZENIA + 4 ))
wolne() { .venv/bin/python -I silnik-rust/pomiar/wolne_polaczenia.py; }

workery() {  # ile workerów zmieści baza teraz (najwyżej nproc)
    local w=$(( $(wolne) - TURBO_SILNIK_POLACZENIA - 4 ))
    [ "$w" -gt "$(nproc)" ] && w=$(nproc)
    [ "$w" -lt 4 ] && w=4
    echo "$w"
}

rss() {  # rss <nazwa pid-file> <etykieta>: RSS procesu i jego dzieci (MB)
    local pid; pid=$(cat "$KATALOG/$1.pid")
    local r=0 s=0
    for p in $pid $(pgrep -P "$pid"); do
        r=$(( r + $(awk '/^VmRSS/ {print $2}' "/proc/$p/status") ))
        s=$(( s + $(awk '/^VmHWM/ {print $2}' "/proc/$p/status") ))
    done
    printf '%s\t%s\t%s\t%s\n' "$1" "$2" $((r / 1024)) $((s / 1024)) | tee -a "$W/rss.tsv"
}

seria() {  # seria <etykieta> <port> <adres>
    for c in 1 8 32; do
        cisza
        BEZ_BLOKADY=1 silnik-rust/pomiar/ab.sh "$1" "http://127.0.0.1:$2$3" "$c" "$TSV"
    done
}

robot() {  # robot <etykieta> <port> <oproznij|"">
    for c in 1 8 32; do
        cisza
        echo "load przed robotem: $(cut -d' ' -f1 /proc/loadavg)"
        .venv/bin/python -I bench/robot.py "http://127.0.0.1:$2" --adresy "$ROBOT/adresy.txt" \
            --wspolbieznosc "$c" --przebiegi "${PRZEBIEGI:-5}" ${3:+--oproznij "$3"} \
            --etykieta "$1" --wyniki "$ROBOT/wyniki.tsv" | tail -1
        sleep 30
    done
}

ab_redis() {
    local w; w=$(workery); echo "workery: $w"
    $S stop; $S atrapy; eval "$FLUSH_REDIS"
    $S python-sam $REDIS "$w"
    curl -s -o /dev/null "http://127.0.0.1:8352$STRONA"
    seria "python-${w}w-trafienie-redis" 8352 "$STRONA"
    seria "python-${w}w-signposting" 8352 "$ZESTAW"
    rss python-sam "ab-redis-${w}w"
    $S stop python-sam
    $S python-za $REDIS "$w"; $S silnik $REDIS; sleep 2
    seria "silnik+python-${w}w-trafienie-redis" 8350 "$STRONA"
    seria "silnik+python-${w}w-signposting" 8350 "$ZESTAW"
    rss silnik ab-redis
    # Chybienie w silniku (pusta baza Redis 1): klucz, odcisk, GET, przekazanie
    # do Turbo, które trafia w swój wpis (baza 0).
    $S stop silnik; $S silnik redis://127.0.0.1:8360/1; sleep 2
    seria "silnik+python-${w}w-chybienie-proxy" 8350 "$STRONA"
    rss silnik ab-chybienie
    $S stop
}

ab_memcached() {
    local w; w=$(workery); echo "workery: $w"
    $S stop; $S atrapy
    $S python-sam $MC "$w"
    curl -s -o /dev/null "http://127.0.0.1:8352$STRONA"
    seria "python-${w}w-trafienie-memcached" 8352 "$STRONA"
    $S stop python-sam
    $S python-za $MC "$w"; $S silnik $MC; sleep 2
    seria "silnik+python-${w}w-trafienie-memcached" 8350 "$STRONA"
    rss silnik ab-memcached
    $S stop
}

robot_pomiary() {
    local w; w=$(workery); echo "workery: $w"
    $S stop; $S atrapy
    $S python-za $REDIS "$w"; $S silnik $REDIS; sleep 2
    robot "silnik-rust+python-${w}w" 8350 "$FLUSH_REDIS"
    PRZEBIEGI=3 robot "silnik-rust+python-${w}w-cieply" 8350 ""
    rss silnik robot
    rss python-za "robot-${w}w"
    $S stop silnik; $S stop python-za
    $S python-sam $REDIS "$w"
    robot "python-szybszy-cache-${w}w" 8352 "$FLUSH_REDIS"
    PRZEBIEGI=3 robot "python-szybszy-cache-${w}w-cieply" 8352 ""
    rss python-sam "robot-${w}w"
    $S stop
}

pod_blokada() {  # pod_blokada <funkcja>
    # Połączenia z bazą trzymają też bezczynne serwery innych sesji: czekamy
    # na nie bez blokady (do ~2 h), a pod blokadą sprawdzamy jeszcze raz.
    for _ in $(seq 240); do
        if [ "$(wolne)" -ge "$CHCE" ]; then
            flock "$BLOKADA" "$0" "_$1" && return 0
            [ $? -ne 3 ] && return 1
        fi
        sleep 30
    done
    echo "baza bez wolnych połączeń od 2 h, $1 pominięte" >&2
    return 1
}

case ${1:-wszystko} in
    _*)
        cisza
        # Pod blokadą: połączeń mogło ubyć — kod 3 = spróbuj jeszcze raz później.
        [ "$(wolne)" -ge "$CHCE" ] || exit 3
        case $1 in
            _ab_redis) ab_redis ;;
            _ab_memcached) ab_memcached ;;
            _robot) robot_pomiary ;;
        esac ;;
    ab) pod_blokada ab_redis; pod_blokada ab_memcached ;;
    robot) pod_blokada robot ;;
    wszystko) pod_blokada ab_redis; pod_blokada ab_memcached; pod_blokada robot ;;
esac
