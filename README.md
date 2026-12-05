# DSpace Turbo

Lekki frontend do DSpace 10, tylko do odczytu, renderowany w całości na
serwerze (Django + HTMX). Czyta bazę PostgreSQL DSpace'a i Solr bezpośrednio.
Logowanie, deponowanie i administracja zostają w Angularze (panel).

- Specyfikacja: [docs/specyfikacja.md](docs/specyfikacja.md)
- Plan pomiarów, indeksy, cache: [TODO.md](TODO.md)

## Stan

Faza 0: szkielet, moduł widoczności (`turbo/widocznosc.py`), metadane
z regułami DSpace'a 10 (`turbo/metadane.py`), rola tylko do odczytu,
obraz Dockera i nakładka compose z socketem PostgreSQL. Stron jeszcze nie ma.

## Lokalnie (na stosie `../dspace-iplweb`)

```bash
uv sync
# .env: DSPACE_DB_HOST (IP kontenera bazy albo katalog socketu),
#       DSPACE_DB_PASSWORD, DSPACE_REST_URL — wzór w turbo_site/settings.py
make rola      # załóż/odśwież rolę dspace_turbo w bazie stosu
make test      # testy, w tym parytet z REST DSpace'a
make uruchom   # runserver
```

`make test` łączy się dodatkowo jako właściciel bazy (hasło z
`../dspace-iplweb/.env`, czytane w chwili uruchomienia), żeby testy
przypadków brzegowych mogły zmieniać dane w transakcji wycofywanej na końcu.

## Zasada bezpieczeństwa

O tym, co widzi anonim, decyduje wyłącznie `turbo/widocznosc.py`
i `turbo/metadane.py`. Test parytetu (`tests/test_parytet_rest.py`) porównuje
każdą decyzję z REST DSpace'a i blokuje wydanie przy każdej różnicy.
