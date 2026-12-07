#!/usr/bin/env bash
# Wszystkie pomiary silnika po kolei (README: Pomiary). Wyniki: wyniki/ab.tsv,
# wyniki/rss.tsv, robot: wspólny plik bliźniaków (Go/Rust/Python).
#
#   silnik-rust/pomiar/pomiar.sh [ab|robot|wszystko]
set -euo pipefail
cd "$(dirname "$0")/../.."
S=silnik-rust/stanowisko.sh
AB=silnik-rust/pomiar/ab.sh
W=silnik-rust/pomiar/wyniki
mkdir -p "$W"
TSV=$W/ab.tsv
[ -f "$TSV" ] || printf 'etykieta\turl\tc\tn\treq_s\tp50_ms\tp95_ms\tp99_ms\tbajty\tbledy\tuwagi\n' > "$TSV"
[ -f "$W/rss.tsv" ] || printf 'proces\tetykieta\trss_mb\tszczyt_mb\n' > "$W/rss.tsv"
WORKERY=$(nproc)
REDIS=redis://127.0.0.1:8360/0
MC=memcached://127.0.0.1:8361
STRONA=/entities/publication/0157eef4-2dc8-4ddd-8124-94cdabc15f6e
ZESTAW=/signposting/linksets/0157eef4-2dc8-4ddd-8124-94cdabc15f6e/json
ROBOT=/tmp/claude-1000/s/116220275854/scratchpad/robot
FLUSH_REDIS="docker exec silnik-rust-redis redis-cli FLUSHALL >/dev/null"
BLOKADA=/tmp/claude-1000/s/116220275854/scratchpad/pomiar.lock

rss() {  # rss <nazwa pid-file> <etykieta>: RSS procesu i jego dzieci (MB)
    local pid; pid=$(cat "/tmp/claude-1000/s/116220275854/scratchpad/silnik-rust/$1.pid")
    local pidy; pidy="$pid $(pgrep -P "$pid" | tr '\n' ' ')"
    local r=0 s=0
    for p in $pidy; do
        r=$(( r + $(awk '/^VmRSS/ {print $2}' /proc/$p/status) ))
        s=$(( s + $(awk '/^VmHWM/ {print $2}' /proc/$p/status) ))
    done
    printf '%s\t%s\t%s\t%s\n' "$1" "$2" $((r / 1024)) $((s / 1024)) | tee -a "$W/rss.tsv"
}

seria() {  # seria <etykieta> <port> <adres>
    for c in 1 8 32; do "$AB" "$1" "http://127.0.0.1:$2$3" "$c" "$TSV"; done
}

robot() {  # robot <etykieta> <port> <oproznij|"">
    for c in 1 8 32; do
        flock "$BLOKADA" bash -c '
            until LC_ALL=C awk -v n=$(nproc) "{exit !(\$1 < n/4)}" /proc/loadavg; do sleep 15; done
            echo "load przed robotem: $(cut -d" " -f1 /proc/loadavg)" >&2
            "$@"; sleep 30' _ \
            .venv/bin/python -I "$ROBOT/robot.py" "http://127.0.0.1:$2" --adresy "$ROBOT/adresy.txt" \
            --wspolbieznosc "$c" --przebiegi "${PRZEBIEGI:-5}" ${3:+--oproznij "$3"} \
            --etykieta "$1" --wyniki "$ROBOT/wyniki.tsv" | tail -1
    done
}

ab_pomiary() {
    $S stop; $S atrapy
    eval "$FLUSH_REDIS"
    # Turbo samo, Redis
    $S python-sam $REDIS "$WORKERY"
    curl -s -o /dev/null -H "Host: localhost" "http://127.0.0.1:8352$STRONA"
    seria python-trafienie-redis 8352 "$STRONA"
    seria python-signposting 8352 "$ZESTAW"
    rss python-sam ab-redis
    $S stop python-sam
    # Silnik + Turbo za nim, Redis
    $S python-za $REDIS "$WORKERY"; $S silnik $REDIS
    sleep 2
    seria silnik-trafienie-redis 8350 "$STRONA"
    seria silnik-signposting 8350 "$ZESTAW"
    rss silnik ab-redis
    # Chybienie w silniku (pusta baza Redis 1) → przekazanie do Turbo, które trafia w swój wpis.
    $S stop silnik; $S silnik redis://127.0.0.1:8360/1
    sleep 2
    seria silnik-chybienie-proxy 8350 "$STRONA"
    rss silnik ab-chybienie
    $S stop silnik; $S stop python-za
    # memcached
    $S python-sam $MC "$WORKERY"
    curl -s -o /dev/null "http://127.0.0.1:8352$STRONA"
    seria python-trafienie-memcached 8352 "$STRONA"
    $S stop python-sam
    $S python-za $MC "$WORKERY"; $S silnik $MC
    sleep 2
    seria silnik-trafienie-memcached 8350 "$STRONA"
    rss silnik ab-memcached
    $S stop silnik; $S stop python-za
}

robot_pomiary() {
    $S stop; $S atrapy
    $S python-za $REDIS "$WORKERY"; $S silnik $REDIS
    sleep 2
    robot silnik-rust+python-32w 8350 "$FLUSH_REDIS"
    PRZEBIEGI=3 robot silnik-rust+python-32w-cieply 8350 ""
    rss silnik robot
    $S stop silnik; $S stop python-za
    $S python-sam $REDIS "$WORKERY"
    robot python-szybszy-cache-32w 8352 "$FLUSH_REDIS"
    PRZEBIEGI=3 robot python-szybszy-cache-32w-cieply 8352 ""
    rss python-sam robot
    $S stop
}

case ${1:-wszystko} in
    ab) ab_pomiary ;;
    robot) robot_pomiary ;;
    wszystko) ab_pomiary; robot_pomiary ;;
esac
