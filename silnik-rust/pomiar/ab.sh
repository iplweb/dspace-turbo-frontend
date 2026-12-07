#!/usr/bin/env bash
# Jeden pomiar ApacheBench pod wspólną blokadą: czeka na cichą maszynę
# (load < nproc/4, bez cudzego pytest/ab — najwyżej ~10 min), rozgrzewka,
# potem -n N -c C. Dopisuje wiersz TSV (percentyle z ab -e, w ms z ułamkiem).
#
#   silnik-rust/pomiar/ab.sh <etykieta> <url> <c> <plik.tsv>
#   N=5000 AE="br, gzip" — zmienne środowiskowe
set -euo pipefail
export LC_ALL=C
ETYKIETA=$1; URL=$2; C=$3; WYNIK=$4
N=${N:-5000}
AE=${AE:-br, gzip}
BLOKADA=/tmp/claude-1000/s/116220275854/scratchpad/pomiar.lock
CSV=$(mktemp -p /tmp/claude-1000/s/116220275854/scratchpad ab.XXXXXX)
# BEZ_BLOKADY=1: wywołujący już trzyma blokadę (pomiar.sh, cała para konfiguracji).
if [ "${BEZ_BLOKADY:-0}" = 1 ]; then BLOKUJ=(); else BLOKUJ=(flock "$BLOKADA"); fi
"${BLOKUJ[@]}" bash -s -- "$ETYKIETA" "$URL" "$C" "$WYNIK" "$N" "$AE" "$CSV" <<'SKRYPT'
set -euo pipefail
ETYKIETA=$1; URL=$2; C=$3; WYNIK=$4; N=$5; AE=$6; CSV=$7
start=$(date +%s)
until LC_ALL=C awk -v n="$(nproc)" '{exit !($1 < n/4)}' /proc/loadavg; do sleep 15; done
# Cudze pytest/ab (bez czekających na flock), najwyżej ~10 min.
for _ in $(seq 40); do
    # Dokładne nazwy: inne procesy z „pytest” w argumentach (np. --slice=pytest.slice) się nie liczą.
    { pgrep -x ab >/dev/null || pgrep -f '(^|/)(pytest|py\.test)( |$)|-m pytest' >/dev/null; } || break
    sleep 15
done
load=$(cut -d' ' -f1 /proc/loadavg)
ab -q -n 300 -c "$C" -H "Accept-Encoding: $AE" "$URL" >/dev/null
out=$(ab -q -n "$N" -c "$C" -H "Accept-Encoding: $AE" -e "$CSV" "$URL")
rps=$(awk '/^Requests per second/ {print $4}' <<<"$out")
dl=$(awk '/^Document Length/ {print $3}' <<<"$out")
non2xx=$(awk '/^Non-2xx responses/ {print $3}' <<<"$out")
# „Failed requests” liczy też różną długość treści (Length) — przy gzipie
# Django z losowym dopełnieniem (BREACH) to każda odpowiedź. Błąd = non-2xx,
# Connect, Receive, Exceptions; różne długości osobno w uwagach.
pole() { grep -oP "$1: \K[0-9]+" <<<"$out" || echo 0; }
failed=$(( $(pole Connect) + $(pole Receive) + $(pole Exceptions) ))
dlugosc=$(pole Length)
p() { awk -F, -v p="$1" '$1 == p {print $2}' "$CSV"; }
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\tload=%s czekano_s=%s dlugosc_rozna=%s\n' "$ETYKIETA" "$URL" "$C" "$N" \
    "$rps" "$(p 50)" "$(p 95)" "$(p 99)" "$dl" "$(( ${failed:-0} + ${non2xx:-0} ))" \
    "$load" "$(( $(date +%s) - start ))" "$dlugosc" | tee -a "$WYNIK"
sleep 30
SKRYPT
rm -f "$CSV"
