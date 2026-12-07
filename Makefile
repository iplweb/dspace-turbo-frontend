# Lokalny dev na stosie ../dspace-iplweb (DSpace 10.1 z danymi demo).
STOS ?= ../dspace-iplweb
KONTENER_DB ?= dspace-iplweb-db-1

.PHONY: rola test lint uruchom configure web-configure messages fonts pdfjs appearance-export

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

# Tłumaczenia: wyciągnij teksty do locale/*/LC_MESSAGES/django.po, skompiluj .mo
# (commitujemy oba: obraz Dockera nie potrzebuje gettext) i sprawdź, czy nic
# nie zostało bez tłumaczenia. Instrukcja: docs/i18n.md.
MAKEMESSAGES_IGNORE = --ignore=.venv --ignore=staticroot --ignore=tests --ignore=bin --ignore=deploy --ignore=wtyczki
messages:
	uv run python manage.py makemessages --all --no-obsolete --add-location=file $(MAKEMESSAGES_IGNORE)
	uv run python manage.py compilemessages --ignore=.venv
	# Wtyczki mają własne locale/ (docs/plugins.md).
	for w in wtyczki/*/locale; do (cd $$w/.. && uv run python $(CURDIR)/manage.py makemessages --all --no-obsolete --add-location=file && uv run django-admin compilemessages); done
	uv run pytest -q tests/test_tlumaczenia.py

# Czcionki z ustawień wyglądu do turbo/static/turbo/fonty (gitignored; obraz
# Dockera robi to sam przy budowaniu).
fonts:
	uv run python bin/fonts.py

# pdf.js dla wtyczki podglad_pdf (gitignored, jak czcionki).
pdfjs:
	uv run python wtyczki/podglad_pdf/pobierz.py

# Zestawy wyglądu i wektory testowe z silnika dspace-iplweb (TypeScript, tsx).
# ENGINE: katalog engine/ silnika; APPEARANCE_BUILD: katalog z node_modules/.bin/tsx.
COMBO ?= ../dspace-iplweb-demo-combo/images/frontend
ENGINE ?= $(COMBO)/overlay/src/app/appearance/engine
APPEARANCE_BUILD ?= $(COMBO)/appearance
appearance-export:
	$(APPEARANCE_BUILD)/node_modules/.bin/tsx bin/appearance_export.mts $(ENGINE) . "$(THEME_JSON)"
