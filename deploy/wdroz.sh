#!/usr/bin/env bash
# Wdrożenie kolejnej wersji Turbo na host z usługą systemd (deploy/README.md).
#
#   deploy/wdroz.sh HOST [KATALOG]        np. deploy/wdroz.sh repo.example.edu
#
# HOST: cel dla ssh (alias z ~/.ssh/config też); użytkownik z sudo.
# KATALOG: kod na serwerze, domyślnie /opt/turbo/app.
# Kroki: czcionki lokalnie (serwer nie musi mieć dostępu do npm), rsync kodu
# z bieżącego katalogu roboczego, uv sync, collectstatic, restart, zdrowie.
set -euo pipefail

HOST=${1:?użycie: $0 HOST [KATALOG]}
KATALOG=${2:-/opt/turbo/app}
REPO=$(cd "$(dirname "$0")/.." && pwd)
cd "$REPO"

[ -d turbo/static/turbo/fonty ] || uv run python bin/fonts.py
[ -f wtyczki/podglad_pdf/static/podglad_pdf/pdfjs/pdf.min.mjs ] || uv run python wtyczki/podglad_pdf/pobierz.py

echo "== $(git describe --always --dirty) → $HOST:$KATALOG"
rsync -az --delete --rsync-path="sudo rsync" --chown=root:turbo --chmod=D755,F644 \
    --exclude .git --exclude .venv --exclude .env --exclude '.env.bak-*' \
    --exclude /staticroot --exclude /media-cache --exclude /appearance.json \
    --exclude __pycache__ --exclude bench --exclude tests --exclude /silnik-rust \
    ./ "$HOST:$KATALOG/"

ssh "$HOST" "set -euo pipefail
    cd '$KATALOG'
    # .venv i staticroot należą do turbo (uv i collectstatic jako turbo).
    sudo install -d -o turbo -g turbo .venv staticroot
    sudo -u turbo -H env UV_CACHE_DIR=/opt/turbo/.cache/uv \
        uv sync --frozen --no-dev
    sudo -u turbo -H sh -c 'set -a; . /etc/turbo/turbo.env; set +a; \
        .venv/bin/python manage.py collectstatic --noinput -v0'
    sudo systemctl restart turbo
    for i in \$(seq 30); do
        curl -fsS http://127.0.0.1:8100/__turbo__/zdrowie && echo && exit 0
        sleep 1
    done
    sudo journalctl -u turbo -n 40 --no-pager
    exit 1"
