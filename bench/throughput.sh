#!/usr/bin/env bash
# Server-side throughput: ApacheBench against each frontend, one URL at a time.
# Prints requests/s and the median and 95th percentile latency in ms.
#
#   bench/throughput.sh <base-url> <label> <path>... > results/throughput-<label>.tsv
#
# Env: N (requests per run, default 400), CONCURRENCY ("1 8"), UA (User-Agent;
# default a desktop Chrome, so dspace-angular does NOT use its bot SSR cache;
# set UA=Googlebot/2.1 to measure the bot cache).
set -euo pipefail
export LC_ALL=C
BASE=$1; LABEL=$2; shift 2
N=${N:-400}
CONCURRENCY=${CONCURRENCY:-1 8}
UA=${UA:-Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36}
printf 'frontend\tpath\tconcurrency\treq_per_s\tp50_ms\tp95_ms\terrors\n'
for path in "$@"; do
    for c in $CONCURRENCY; do
        # warm-up, not counted
        ab -q -n 20 -c "$c" -H "User-Agent: $UA" -H "Accept-Encoding: gzip" \
            "$BASE$path" > /dev/null
        out=$(ab -q -n "$N" -c "$c" -H "User-Agent: $UA" -H "Accept-Encoding: gzip" \
            "$BASE$path")
        rps=$(awk '/^Requests per second/ {print $4}' <<<"$out")
        p50=$(awk '$1 == "50%" {print $2}' <<<"$out")
        p95=$(awk '$1 == "95%" {print $2}' <<<"$out")
        # not "Failed requests": ab counts every change of length (dynamic
        # pages) as failed; only exceptions and non-2xx answers are errors
        exc=$(grep -oP 'Exceptions: \K[0-9]+' <<<"$out" || echo 0)
        non2xx=$(awk '/^Non-2xx responses/ {print $3}' <<<"$out")
        printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$LABEL" "$path" "$c" "$rps" "$p50" \
            "$p95" "$((exc + ${non2xx:-0}))"
    done
done
