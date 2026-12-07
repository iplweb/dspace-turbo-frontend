#!/usr/bin/env bash
# Wdrożenie silnika (silnik-rust/) na host z usługą turbo-silnik
# (deploy/README.md, "Rust engine in front of gunicorn").
#
#   deploy/wdroz-silnik.sh HOST
#
# Buduje binarkę lokalnie (glibc serwera musi być co najmniej taki, jakiego
# wymaga binarka: sprawdza to przed kopiowaniem), kopiuje ją obok poprzedniej
# (turbo-silnik.prev), restartuje usługę i sprawdza, czy odpowiada.
set -euo pipefail

HOST=${1:?użycie: $0 HOST}
REPO=$(cd "$(dirname "$0")/.." && pwd)
BINARKA=$REPO/silnik-rust/target/release/turbo-silnik

(cd "$REPO/silnik-rust" && cargo build --release)

wymaga=$(objdump -T "$BINARKA" | grep -o 'GLIBC_[0-9.]*' | sed 's/GLIBC_//' | sort -uV | tail -1)
ma=$(ssh "$HOST" "ldd --version | head -1 | grep -o '[0-9.]*\$'")
if [ "$(printf '%s\n%s\n' "$wymaga" "$ma" | sort -V | head -1)" != "$wymaga" ]; then
    echo "binarka wymaga glibc $wymaga, serwer ma $ma — zbuduj dla x86_64-unknown-linux-musl" >&2
    exit 1
fi

echo "== $(git -C "$REPO" describe --always --dirty) → $HOST:/opt/turbo/silnik (glibc $wymaga ≤ $ma)"
scp -q "$BINARKA" "$HOST:/tmp/turbo-silnik.nowy"
ssh "$HOST" "set -euo pipefail
    sudo install -d -o root -g root -m 755 /opt/turbo/silnik
    if [ -f /opt/turbo/silnik/turbo-silnik ]; then
        sudo cp -p /opt/turbo/silnik/turbo-silnik /opt/turbo/silnik/turbo-silnik.prev
    fi
    sudo install -o root -g root -m 755 /tmp/turbo-silnik.nowy /opt/turbo/silnik/turbo-silnik
    rm -f /tmp/turbo-silnik.nowy
    sudo systemctl restart turbo-silnik
    for i in \$(seq 30); do
        curl -fsS http://127.0.0.1:8350/__turbo__/zdrowie && echo && exit 0
        sleep 1
    done
    sudo journalctl -u turbo-silnik -n 40 --no-pager
    exit 1"
