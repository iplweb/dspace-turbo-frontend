# TODO

## Faza 1: metadane wirtualne encji — reguły z REST DSpace'a

- [ ] Wirtualna wartość (relacja encji, `authority = virtual::<id>`) z tym samym
      `(pole, place)` co wartość z bazy **wypiera ją** w REST: `ItemServiceImpl`
      kładzie wirtualne na początku listy, sortowanie jest stabilne, a
      `MetadataConverter` trzyma wartości w `TreeSet` po `place` (pierwsza
      wygrywa). Przykład w demo: rekord `2d48f798-…`, „Anderson, L” (place 0)
      znika, w jego miejscu „Ciccarelli, Chiara” z encji. Turbo musi to odtworzyć.
      Test parytetu na razie pomija takie klucze (`tests/test_parytet_rest.py`).

## Wydajność: pomiary i indeksy PostgreSQL (po fazie 1)

Profil zrobiony 2026-12-05 na kopii demo ×100: `docs/profil-postgresql.md`,
indeksy do założenia przez właściciela bazy: `sql/turbo_indeksy.sql`.
Poprawki 1 (odcisk) i 2 (powiązania) z raportu wdrożone, 3 częściowo
(`server_side_binding`).

- [ ] Numery pól metadanych i UUID grupy Anonymous jako stałe w SQL
      (raport, poprawka 3): krótsze plany, warunek indeksu custom URL.
- [ ] Założyć indeksy z `sql/turbo_indeksy.sql` na stosie docelowym
      (na lokalnym demo NIE zakładane: baza wspólna z inną sesją).
- [ ] Signposting z REST (~10 ms) to teraz największy koszt strony bez cache.

Robimy, gdy jest strona rekordu i wyszukiwarka, czyli gdy jest co mierzyć.

### Pomiar bazowy (2026-12-05, lokalny stos dspace-iplweb, DSpace 10.1, demo)

Strona rekordu `/items/0157eef4-…` (rekord z największą liczbą metadanych):

- Angular: serwer oddaje pustą skorupę (1,1 KB, brak SSR dla rekordu, także
  dla UA Googlebota, **[do sprawdzenia]** dlaczego). Headless Chromium do
  pojawienia się tytułu: **1,8 s zimny cache, 0,5 s ciepły**; 57 żądań,
  w tym 26 do REST; ~1,3 MB (sam `main.js` 605 KB skompresowany).
- SQL potrzebny do tej samej strony (widoczność, metadane, pliki
  z politykami, relacje, handle): **~3,3 ms łącznie** (psql przez
  `docker exec`, bez cache).
- Do dołożenia po fazie 1: czas renderu szablonu Django, trafienie w cache,
  wyszukiwarka (Solr) i to samo na dużej bazie.

### Pomiar fazy 1 (2026-12-05, ten sam stos, gunicorn 4 workery, LocMemCache)

Serwer (`ab`, bez TLS, 127.0.0.1):

| Strona | Cache trafiony | Bez cache, 8 naraz | Bez cache, 1 naraz |
|---|---|---|---|
| Publikacja `0157eef4-…` | p50 1 ms, ~6200 req/s | p50 28 ms, 278 req/s | p50 11 ms |
| Osoba z 190 publikacjami `b1b2c768-…` | p50 1 ms, ~6300 req/s | p50 45 ms, 171 req/s | p50 19 ms |

Bez cache: 8 zapytań SQL (~4,4 ms), Signposting z REST ~10 ms, reszta to
szablon. Przeglądarka (headless Chromium, czas do nagłówka z treścią):

| | Angular | Turbo |
|---|---|---|
| Publikacja, 1. wizyta | 855 ms, 56 żądań | 36 ms, 1 żądanie |
| Publikacja, kolejne | 530–1120 ms | 30–33 ms |
| Osoba, 1. wizyta | 2010 ms, 86 żądań | 30 ms, 1 żądanie |
| Osoba, kolejne | ~500 ms | ~30 ms |

Zastrzeżenie: Angular przez Caddy + TLS + Tailscale, Turbo lokalnie bez TLS —
część różnicy to sieć, ale nie rząd wielkości.

- [ ] Signposting (~10 ms z REST przy każdym chybieniu): osobny cache
      z kluczem odcisku albo składanie linków samemu z bazy.
- [ ] Redis zamiast LocMemCache (teraz każdy worker ma własny cache, więc
      pierwsze wejście trafia w zimny cache do 4 razy).

### Pomiar fazy 2 (2026-12-05): wyszukiwarka i przeglądanie

Serwer, bez cache (Solr + 3 zapytania SQL na listę): wyszukiwanie p50 4 ms
(1 naraz) / 8–9 ms (8 naraz, ~900 req/s); rekordy autora 4 ms; lista autorów
1 ms. Z cache: 0–1 ms, 7–17 tys. req/s. REST DSpace'a na to samo zapytanie:
24–30 ms (sam endpoint `search/objects`, bez faset).

Przeglądarka (czas do pierwszego wyniku na liście):

| | Angular | Turbo |
|---|---|---|
| Szukaj „dengue” | 1150 ms, 85 żądań | 33–44 ms, 2 żądania |
| Rekordy autora (190) | 610 ms, 75 żądań | 31–39 ms, 2 żądania |
| Lista autorów | 520 ms, 56 żądań | 31 ms, 2 żądania |

Drugie żądanie Turbo to htmx (cache przeglądarki na dobę).

- [ ] htmx (52 KB) idzie bez kompresji: WhiteNoise kompresuje tylko przy
      `collectstatic`. W obrazie: `collectstatic` + `CompressedStaticFilesStorage`
      (17 KB gzip), albo kompresja w Caddy.
- [ ] Autorzy na listach wyników z metadanych wirtualnych (relacje encji):
      publikacje z autorami-encjami pokazują dziś tylko datę.
- [ ] `/browse/srsc` (słownik hierarchiczny) idzie do panelu.

### Pomiary

- [ ] Benchmark (`oha`) turbo vs Angular SSR na tych samych adresach: strona
      rekordu prosta i `/full`, Person z wieloma publikacjami, wyszukiwarka
      z fasetami, browse po autorze, strona główna, kolekcja.
      Osobno: zimny cache i cache trafiony.
- [ ] Logowanie zapytań na żądanie (`django-debug-toolbar` lokalnie albo
      middleware liczące liczbę i czas zapytań). Cel: stała liczba zapytań na
      stronę, bez N+1.
- [ ] `pg_stat_statements` na kontenerze `db` i `EXPLAIN (ANALYZE, BUFFERS)`
      dla każdego zapytania turbo.
- [ ] **Dane demo są za małe** (518 rekordów, 8,4 tys. metadanych): przy takiej
      skali każdy plan to seq scan i nic nie widać. Do pomiarów indeksów
      potrzebna większa baza: kopia klienta albo syntetyczne powielenie demo
      (np. ×200, ~100 tys. rekordów, ~2 mln `metadatavalue`).

### Kandydaci na indeksy (z przeglądu `pg_indexes`, 2026-12-05; nic nie mierzone)

- [ ] `relationship`: jest tylko unikalny `(left_id, type_id, right_id)`.
      Brak indeksu od strony `right_id`, a strona Person/OrgUnit/Journal szuka
      właśnie po `right_id` (np. publikacje danej osoby). Kandydat:
      `(right_id, type_id)`, ew. z `right_place`.
- [ ] `resourcepolicy`: są osobne indeksy na `dspace_object`, `action_id`,
      `epersongroup_id`. Sprawdzenie widoczności to zawsze trójka
      `dspace_object + action_id = 0 + grupa Anonymous` → kandydat compound
      `(dspace_object, action_id, epersongroup_id)` albo częściowy
      `WHERE action_id = 0`.
- [ ] `metadatavalue`: jest `(dspace_object_id)` i
      `(metadata_field_id, dspace_object_id)`. Do odczytu całego rekordu
      w kolejności sprawdzić `(dspace_object_id, metadata_field_id, place)`
      (covering, bez sortowania). Do `dspace.customurl` lookup po wartości:
      indeks na `text_value` częściowy dla tego jednego pola.
- [ ] `item.last_modified`: brak indeksu. Potrzebny, jeśli „ostatnio dodane”
      albo licznik generacji cache (`max(last_modified)`) idą z bazy, a nie
      z Solra.
- [ ] `handle`: dwa identyczne indeksy na `handle` (`handle_handle_key`
      i `handle_handle_idx`). Nie nasza sprawa, ale warto zgłosić upstream.

### Zasady dla własnych indeksów w bazie DSpace'a

- [ ] Prefiks nazw `turbo_`, żeby nie zderzyć się z przyszłymi migracjami
      Flyway DSpace'a. Flyway sprawdza sumy kontrolne swoich migracji, nie
      obce indeksy, ale nazwa może kolidować.
      **[do sprawdzenia]** czy `dspace database migrate` nic nie psuje.
- [ ] `CREATE INDEX CONCURRENTLY`, skrypt idempotentny (`IF NOT EXISTS`),
      zakładany przy wdrożeniu turbo. Rola `dspace_turbo` jest read-only, więc
      indeksy zakłada właściciel bazy (`dspace`).
- [ ] Każdy indeks z pomiarem przed i po w tym pliku albo w README.

### Solr przez Unix socket

- [ ] Zmierzyć narzut TCP (sieć dockerowa, keep-alive) vs czas zapytania
      Solra. Jeśli warto: `jetty-unixdomain-server-10.0.22.jar` + XML
      konnektora w obrazie `dspace-solr`, socket na woluminie, `httpx` z `uds=`.
      Backend DSpace'a zostaje na TCP. Szczegóły w spec, rozdz. 2.

## Cache całych stron

Szczegóły w `docs/specyfikacja.md`, rozdz. 9.

- [ ] Middleware/dekorator cache całej strony dla anonimów (opis w spec).
- [ ] Pomiar trafień w cache (nagłówek `X-Turbo-Cache: hit|miss`).
- [ ] Ewentualnie mikrocache w Caddy przed turbo (1–5 s) na wypadek fali
      ruchu (bot, link z mediów społecznościowych).
