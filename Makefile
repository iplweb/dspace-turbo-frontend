# Lokalny dev na stosie ../dspace-iplweb (DSpace 10.1 z danymi demo).
STOS ?= ../dspace-iplweb
KONTENER_DB ?= dspace-iplweb-db-1

.PHONY: rola test lint uruchom configure web-configure

# Hasło właściciela bazy czytamy z .env stosu w chwili uruchomienia,
# nie kopiujemy go do repo Turbo.
WLASCICIEL_DSN = postgresql://dspace:$$(grep '^POSTGRES_PASSWORD=' $(STOS)/.env | cut -d= -f2-)@$$(docker inspect $(KONTENER_DB) -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' | cut -d' ' -f1):5432/dspace

rola:  ## Załóż/odśwież rolę dspace_turbo (hasło z .env Turbo)
	. ./.env && docker exec -i $(KONTENER_DB) psql -q -v haslo="$$DSPACE_DB_PASSWORD" -U dspace -d dspace < sql/rola_turbo.sql

test:  ## Testy na lokalnym stosie dspace-iplweb
	@TURBO_TEST_OWNER_DSN="$(WLASCICIEL_DSN)" uv run --env-file .env pytest $(ARGS)

lint:
	uv run ruff format --check . && uv run ruff check .

uruchom:
	uv run --env-file .env python manage.py runserver $(PORT)

# gunicorn jak na produkcji (cache, 4 workery) na adresach bequiet:
# localhost, bequiet (127.0.1.1) i Tailscale. Celowo bez 0.0.0.0.
PORT_SERWERA ?= 8090
serwer:
	uv run --env-file .env gunicorn turbo_site.wsgi -w 4 --capture-output \
		-b 127.0.0.1:$(PORT_SERWERA) -b 127.0.1.1:$(PORT_SERWERA) \
		-b $(shell tailscale ip -4 2>/dev/null | head -1):$(PORT_SERWERA)

# Konfiguracja .env: pytania w terminalu albo formularz w przeglądarce
# (127.0.0.1, jednorazowy token). Oba sprawdzają bazę, Solr, REST i panel.
configure:
	uv run python bin/configure.py tui

web-configure:
	uv run python bin/configure.py web $(if $(NO_BROWSER),--no-browser)
