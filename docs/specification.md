# dspace-turbo-frontend — lekki, serwerowy frontend do DSpace 10 (tylko odczyt)

Stan: szkic specyfikacji, 2026-12-05. Fakty o schemacie, Solrze i trasach
sprawdzone na lokalnym stosie `dspace-iplweb` (DSpace 10.1, dane demo: 518
rekordów, 741 relacji encji) i w `dspace-angular`. Miejsca oznaczone
**[do sprawdzenia]** to rzeczy, których jeszcze nie zweryfikowałem.

## 1. Cel i zakres

Publiczna część repozytorium renderowana w całości na serwerze: HTML
z serwera plus HTMX jako dodatek (strona działa bez JS). Cel: strona rekordu
w kilkadziesiąt milisekund, kilkadziesiąt KB na stronę, zero Angulara
u czytelnika.

**Robimy:** strona główna, lista zbiorów, zbiory i kolekcje, strona rekordu
(prosta, pełna i encje), wyszukiwarka z fasetami, przeglądanie
(autor, tytuł, data, temat), pobieranie plików, miniatury, stare adresy
(handle, legacy bitstream), strony informacyjne, meta tagi dla Google
Scholara, Signposting.

**Nie robimy:** logowanie, deponowanie, workflow, administracja, edycja,
ORCID, request-a-copy, subskrypcje, MyDSpace. To wszystko zostaje w Angularze
(dalej „panel”). DSpace backend, OAI-PMH, sitemapy i serwer handle zostają bez
zmian.

## 2. Technologia

- **Django 5.2 LTS**, Python 3.14, gunicorn (sync, kilka workerów).
  Bez ORM-owych migracji: modele `managed = False` albo surowy SQL tam, gdzie
  EAV metadanych tego wymaga.
- **PostgreSQL przez Unix socket**: kontener `db` i `turbo` współdzielą wolumin
  z `/var/run/postgresql` (`deploy/compose.turbo.yml`). **Wymaga utwardzenia
  `pg_hba`**: obraz postgres ma `local all all trust`, więc kto widzi socket,
  wchodzi jako właściciel bazy. `deploy/postgres/pg_hba.conf`: `dspace_turbo`
  przez socket tylko z hasłem, reszta tylko `peer` z mapą na użytkowników
  kontenera bazy (root przy `docker exec`, postgres). Proces Turbo (UID 10001)
  jest w kontenerze bazy nieznany, więc peer go odrzuca. Sprawdzone na
  jednorazowym kontenerze: `dspace_turbo` z hasłem wchodzi, bez hasła nie,
  `dspace` i `postgres` z zewnątrz są odrzucane. Osobna rola `dspace_turbo`: tylko `SELECT` na
  potrzebnych tabelach, `ALTER ROLE dspace_turbo SET
  default_transaction_read_only = on`. Nawet błąd w kodzie nie zapisze nic do
  bazy DSpace'a.
- **Solr: na start HTTP w sieci dockerowej** (`http://solr:8983/solr/search`),
  `httpx` z pulą połączeń keep-alive. **Unix socket jest wykonalny**:
  Solr 9.8.1 w naszym obrazie stoi na Jetty 10.0.22 i Javie 17, a Jetty 10
  ma `UnixDomainServerConnector`. Brakuje tylko jara
  `jetty-unixdomain-server-10.0.22.jar` i pliku XML konnektora; dokładamy je do
  naszego obrazu `ghcr.io/iplweb/dspace-solr`. Socket na współdzielonym
  woluminie, jak przy PG; `httpx` łączy się przez `transport(uds=...)`.
  Backend DSpace'a zostaje na TCP (SolrJ nie obsługuje UDS), więc Solr
  nasłuchuje na obu. Robimy to po pomiarze (`TODO.md`): zysk to dziesiątki
  mikrosekund na zapytanie przy zapytaniu Solra trwającym milisekundy.
- **REST DSpace'a** tylko do trzech rzeczy: przekierowanie na treść pliku,
  rejestracja odsłon (`viewevents`) i Signposting. Nigdy do renderowania
  strony.
- **HTMX** (~14 KB gz) i jeden plik CSS. Bez bundlera, bez Node w runtime.
- Cache: Redis albo `LocMemCache` na start (patrz rozdz. 9).

## 3. Podział ruchu: turbo i panel

Turbo przejmuje **całą publiczną przestrzeń adresów** głównej domeny.
Angular przechodzi na subdomenę `panel.<domena>`.

- `dspace.ui.url` = domena główna, czyli turbo. Dzięki temu serwer handle,
  OAI-PMH (linki do rekordów), sitemapy i Google trafiają do turbo.
- Linki w mailach DSpace'a (workflow, rejestracja, request-a-copy,
  subskrypcje) też budują się z `dspace.ui.url`. Turbo odsyła takie ścieżki
  przez **302 na `panel.<domena>` z tą samą ścieżką i query stringiem**.
  Lista w rozdz. 4.
- Backend: `rest.cors.allowed-origins` musi zawierać `panel.<domena>`.
  Angular dostaje `ui.url`/`rest.baseUrl` na nową subdomenę.
  **[do sprawdzenia]**: czy coś jeszcze w backendzie używa `dspace.ui.url`
  do odesłania zalogowanego użytkownika (np. Shibboleth/ORCID redirect po
  logowaniu). Wtedy te ścieżki też odsyłamy do panelu.
- Na stronach turbo: link „Zaloguj się” → `panel.<domena>/login`. Na stronie
  rekordu link „Otwórz w panelu” (dla redaktorów).

Alternatywa (Angular pod ścieżką przez `ui.nameSpace`) odpada, bo
`dspace.ui.url` może wskazywać tylko na jedno z dwóch.

## 4. Adresy: komplet tras Angulara

Źródło: `dspace-angular` `app-routes.ts` i `*-routes.ts` modułów.

### Obsługuje turbo

| Adres | Co robi |
|---|---|
| `/` | 301 → `/home` (jak Angular) |
| `/home` | strona główna: news z `cms.home-news`, nagłówek z `cms.home-header` (metadane obiektu Site, rozszerzenie dspace-iplweb), lista zbiorów najwyższego poziomu, ostatnie rekordy |
| `/community-list` | drzewo zbiorów i kolekcji; rozwijanie przez HTMX |
| `/communities/:id` | zbiór (opis, podzbiory, kolekcje, ostatnie rekordy) |
| `/communities/:id/search`, `/subcoms-cols`, `/browse/:browseId` | zakładki zbioru |
| `/collections/:id` | kolekcja |
| `/collections/:id/search`, `/browse/:browseId` | zakładki kolekcji |
| `/items/:id` | rekord; jeśli ma `dspace.entity.type` → 301 na `/entities/...`, jak Angular |
| `/items/:id/full` | pełny rekord (wszystkie metadane) |
| `/entities/:type/:id` i `/entities/:type/:id/full` | rekord encji (Publication, Person, Project, OrgUnit, Journal, JournalVolume, JournalIssue); `:type` małymi literami |
| `/entities/:type/:customurl` | `dspace.customurl` (DSpace 9+): rozwiązanie po wartości metadanej, kanoniczny adres = custom URL, jeśli jest i pasuje do `CUSTOM_URL_VALID_PATTERN` |
| `/items/version/:id` | wersja rekordu → 302 na rekord tej wersji |
| `/handle/:prefix/:suffix` | lookup w tabeli `handle` → 301 na kanoniczny adres obiektu |
| `/id/...` | lookup-by-id, jak wyżej **[do sprawdzenia]** dokładny format |
| `/bitstreams/:id/download` | plik publiczny → 302 na `/server/api/core/bitstreams/:id/content`; niepubliczny → 302 do panelu (logowanie, request-a-copy) |
| `/bitstream/handle/:prefix/:suffix/:filename?sequence=N` | legacy: handle + `sequence_id` → jak wyżej |
| `/bitstream/:prefix/:suffix/:sequence_id/:filename` | legacy, jak wyżej |
| `/search`, `/search/:configuration` | wyszukiwarka (parametry w rozdz. 6) |
| `/browse/:id` | indeksy: `dateissued`, `author`, `title`, `subject` (z `webui.browse.index.*`) |
| `/info/end-user-agreement`, `/info/privacy` | treść z `dspace.agreements.end-user` / `cms.privacy-statement` |
| `/info/accessibility`, `/info/coar-notify-support` | treść statyczna |
| `/robots.txt` | własny; `nofollow` na linkach wyszukiwania (jak Angular #6607) |
| `/sitemap*` | bez zmian, proxy do backendu (jak dziś) |

### Odsyła 302 do panelu (ta sama ścieżka)

`/login`, `/logout`, `/register`, `/forgot`, `/mydspace`, `/submit`,
`/import-external`, `/workspaceitems/*`, `/workflowitems/*`, `/admin/*`,
`/access-control/*`, `/processes/*`, `/profile`, `/notifications/*`,
`/suggestions/*`, `/subscriptions`, `/auditlogs`, `/health`,
`/edit-items/*`, `/external-login/*`, `/review-account/*`,
`/email-confirmation`, `/request-a-copy/*`, `/info/feedback`,
`/statistics/*` (w fazie 1), oraz każda podścieżka obiektu poza wymienionymi
wyżej: `/items/:id/edit`, `/items/:id/bitstreams/new`, `/items/:id/orcid`,
`/items/:id/request-a-copy`, `/items/:id/access-by-token`,
`/items/:id/auditlogs`, `/communities/new`, `/communities/:id/edit`,
`/collections/:id/edit`, `/bitstreams/:id/edit` itd.

Reguła ogólna: nieznana ścieżka pod `/items`, `/entities`, `/communities`,
`/collections`, `/bitstreams` → panel. Zupełnie nieznana ścieżka → 404 turbo.

Test: lista tras wyciągnięta skryptem z `dspace-angular` porównywana z tabelą
routingu turbo. Każda trasa Angulara musi być obsłużona albo odesłana.
Uruchamiany przy każdej aktualizacji DSpace'a.

## 5. Widoczność: najważniejsza część

Czytamy bazę z pominięciem warstwy autoryzacji DSpace'a, więc sami
odtwarzamy jej decyzje dla użytkownika anonimowego. Całość w jednym module
(`turbo/widocznosc.py` plus widoki SQL), nic poza nim nie decyduje o dostępie.

**Rekord widoczny pod adresem**, gdy:
- `item.in_archive = true`,
- `item.withdrawn = false` (wycofany: strona „rekord wycofany” z kodem 410,
  bez metadanych poza tytułem i handle; **[do sprawdzenia]** co dokładnie
  pokazuje DSpace 10 anonimowemu),
- istnieje `resourcepolicy` z `dspace_object = item.uuid`, `action_id = 0`
  (READ), `epersongroup_id = <uuid grupy Anonymous>`,
  `start_date IS NULL OR start_date <= current_date`,
  `end_date IS NULL OR end_date >= current_date`.

`discoverable = false` **nie ukrywa strony** (rekord prywatny jest
dostępny z linku), ukrywa go tylko w wyszukiwarce i przeglądaniu. To
załatwia Solr.

**Metadane** (`turbo/metadane.py`, sprawdzone w źródłach DSpace 10 i testem
parytetu). REST oddaje anonimowi metadane rekordu po czterech krokach i Turbo
robi to samo, w tej kolejności:

1. **Filtr języka, osobno dla każdego pola** (tylko rekordy;
   `DSpaceObjectServiceImpl.getFilteredMetadataValuesByLanguage`). Dla języka
   czytelnika L (obsługiwany z `webui.supported.locales`, inaczej
   `default.locale`): wartości z językiem L, jeśli ich nie ma, to z pierwszym
   obsługiwanym językiem, który coś daje, a gdy nic, to wszystkie. **Wartości
   bez języka znikają, jeśli pole ma choć jedną wartość w pasującym języku**
   (w demo: tematy `z1`, `z3` bez języka znikają, bo `z2` ma `en`).
2. **Pola ukryte** `metadata.hide.*` (domyślnie `dc.description.provenance`,
   `person.email`) znikają w całości.
3. **`security_level`** (tylko rekordy): `NULL` i 0 publiczne, 1 (grupa
   Trusted) i 2 (administrator i właściciel) niewidoczne dla anonima.
4. **Jedna wartość na (pole, place)**: `MetadataConverter` trzyma wartości
   w `TreeSet` po `place`, więc zdublowany `place` (jest w demo) daje jedną
   wartość. REST wybiera ją przypadkowo, Turbo deterministycznie (najniższe
   `metadata_value_id`). Wirtualna wartość encji z tym samym `place` **wypiera**
   wartość z bazy (faza 1, `TODO.md`).

**Pliki:** osobna polityka READ dla Anonymous na bitstreamie, te same warunki
dat. Przyszła `start_date` = embargo: pokazujemy plik z informacją „dostępny
od DATA” i linkiem do request-a-copy w panelu. Pokazujemy pakiet `ORIGINAL`.
Miniatura z `THUMBNAIL` tylko, gdy sama miniatura ma READ dla Anonymous.
`LICENSE`, `TEXT` i reszta ukryte. `bitstream.deleted = true` pomijamy.

**Zbiory i kolekcje:** READ dla Anonymous na obiekcie, analogicznie.

**Test parytetu (blokuje każde wydanie):** dla każdego rekordu, każdego pliku,
każdej kolekcji i każdego zbioru w bazie pytamy REST DSpace'a jako anonim
i porównujemy z decyzją turbo. Każda różnica to czerwony test. Na danych
demo, i opcjonalnie na kopii bazy klienta przed wdrożeniem.

## 6. Wyszukiwanie i przeglądanie: Solr

Rdzeń `search`. Filtry stałe, zawsze doklejane (jak w `SolrServiceImpl`):

```
fq=search.resourcetype:Item
fq=read:g<uuid Anonymous>
fq=-withdrawn:true
fq=-discoverable:false
fq=latestVersion:true          # [do sprawdzenia] czy DSpace 10 filtruje tak samo
```

Pole `read` sprawdzone: wartości `g<uuid grupy>` i `e<uuid osoby>`.

- **Fasety i sortowania** jak w `discovery.xml` danej instalacji.
  Konfigurację (lista filtrów, kolejność, rozmiar faset, sortowania) pobieramy
  **raz przy starcie** z REST (`/server/api/discover/search` i
  `/facets`) i trzymamy w cache. To konfiguracja, nie dane na żądanie, więc
  REST tu nie spowalnia.
- **Parametry URL zgodne z Angularem**, żeby stare linki i zakładki działały:
  `query`, `scope` (uuid zbioru/kolekcji), `configuration`,
  `f.<filtr>=<wartość>,<operator>` (`equals`, `contains`, `authority`, `query`;
  wielokrotnie), `spc.page`, `spc.rpp`, `spc.sf`, `spc.sd`. Przeglądanie:
  `bbm.page`, `bbm.rpp`, `bbm.sd`, `value`, `authority`, `startsWith`.
  **[do sprawdzenia]** pełna lista prefiksów (`spc` i `bbm` to id
  paginacji z komponentów).
- **Przeglądanie** (`webui.browse.index.*`: `dateissued`, `author`, `title`,
  `subject`) idzie też przez rdzeń `search`, pola `bi_*`.
  **[do sprawdzenia]** dokładne nazwy pól (`bi_<n>_dis_value_filter`,
  `bi_sort_<n>_sort` itp.) na żywym indeksie.
- HTMX: zmiana fasety/strony podmienia tylko wyniki (`hx-get` +
  `hx-push-url`), a ten sam URL bez HTMX zwraca całą stronę.
- `searchevents` do statystyk wyszukiwania: w fazie 2, asynchronicznie.

## 7. Strona rekordu

- Metadane: jedno zapytanie po `dspace_object_id` z joinem na
  `metadatafieldregistry` i `metadataschemaregistry`, sortowanie po
  `place`. Wynik to słownik `schema.element.qualifier → [wartości]`.
- **Encje:** tabela `relationship` plus `relationship_type` (etykiety
  `leftward`/`rightward`, `left_place`/`right_place`). Metadane wirtualne
  (np. autorzy publikacji z encji Person) składamy sami według
  `virtual-metadata.xml`. **[do sprawdzenia]** zakres tego, co Angular
  pokazuje na stronie Publication/Person.
- Szablon per typ encji, wspólny szablon dla rekordów bez encji; widok
  `/full`.
- **Google Scholar:** `citation_title`, `citation_author`,
  `citation_publication_date`, `citation_pdf_url`, `citation_doi` itd.,
  mapowanie jak w Angularze (`HeadTagService`).
- **Signposting:** nagłówki `Link` z `/server/signposting/links/<uuid>`,
  w cache razem ze stroną.
- Miniatury: plik z assetstore zamontowanego read-only w kontenerze turbo
  (ścieżka z `internal_id`, **[do sprawdzenia]** schemat katalogów
  assetstore w DSpace 10). Przy S3 (`assetstore.s3.enabled`) fallback na REST.
  Miniatury nie liczą się do statystyk, więc z dysku można.
- Treści CMS z `dspace-iplweb` (`cms.footer`, `cms.theme`, `cms.home-news`)
  czytamy z metadanych obiektu Site. Turbo wygląda wtedy jak strona klienta
  bez osobnej konfiguracji.

## 8. Statystyki

- **Odsłony:** po wysłaniu odpowiedzi (wątek w tle, kolejka w pamięci, nie
  blokuje żądania) `POST /server/api/statistics/viewevents` z `targetId`
  i `targetType` (item, community, collection). Przekazujemy
  `X-Forwarded-For` z prawdziwym IP czytelnika, `User-Agent` i `Referer`.
  Inaczej DSpace nie odfiltruje botów i zapisze wszystko pod IP turbo.
  Backend ma `useProxies = true`; adres turbo musi być w
  `proxies.trusted.ipranges`. Na stosie dspace-iplweb to `172.31.250.0/24`.
- **Pobrania:** idą przez REST `content`, DSpace liczy je sam.
- Test: odsłona strony w turbo → dokument w rdzeniu `statistics` z IP
  klienta, nie kontenera.

## 9. Wydajność

Cele (serwer, bez sieci): strona rekordu p95 < 50 ms, wyszukiwanie p95
< 100 ms, HTML < 40 KB, cały JS < 20 KB gz.

Wydajność to główny powód istnienia turbo, więc cache jest częścią
architektury od pierwszego dnia, a nie optymalizacją na koniec.

### Cache całych stron

Turbo nie ma zalogowanych użytkowników, więc **każda strona jest taka sama dla
każdego czytelnika** (różni się tylko językiem). To idealny przypadek na
cache całej odpowiedzi HTTP, tak jak robi to `cache_page` /
`UpdateCacheMiddleware` + `FetchFromCacheMiddleware` w Django. Jest jeden
problem: wbudowany cache Django unieważnia się wyłącznie przez TTL. Dlatego
robimy cienką własną warstwę na tym samym mechanizmie
(`django.utils.cache`), z kluczem, który sam się dezaktualizuje:

| Strona | Klucz cache | Koszt sprawdzenia | TTL awaryjny |
|---|---|---|---|
| Rekord, `/full`, encja | ścieżka + język + `item.last_modified` + `current_date` | 1 zapytanie po PK (~0,1 ms) | 24 h |
| Zbiór, kolekcja | ścieżka + język + `last_modified` obiektu + generacja | 1 zapytanie po PK | 1 h |
| Wyszukiwarka, browse, strona główna, lista zbiorów | ścieżka + **pełny query string** + język + generacja | 0 zapytań (generacja w cache) | 5 min |
| Strony info, CMS | ścieżka + język + `last_modified` obiektu Site | 1 zapytanie | 24 h |

- **`current_date` w kluczu rekordu**: embargo mija o północy, a zmiana
  polityki nie zawsze zmienia `item.last_modified`.
  **[do sprawdzenia]** czy zmiana `resourcepolicy` bumpuje
  `last_modified` w DSpace 10. Jeśli nie, do klucza dochodzi
  `max(policy_id)` polityk rekordu i jego plików (też tanie).
- **Generacja** = `max(item.last_modified)` w całej bazie, przeliczana
  w tle co 30–60 s i trzymana w cache. Każda zmiana w repozytorium
  dezaktualizuje listy w ciągu minuty, bez hooków w DSpace'ie. Wymaga indeksu
  na `item.last_modified` (patrz `TODO.md`).
- Odpowiedzi HTMX (fragmenty) cache'ujemy osobno: nagłówek `HX-Request`
  w kluczu i `Vary: HX-Request`, żeby przeglądarka i cache nie pomyliły
  fragmentu z całą stroną.
- Backend cache: **Redis** (wspólny dla workerów gunicorna). `LocMemCache`
  tylko w dev, bo każdy worker miałby własną kopię.
- Nagłówek diagnostyczny `X-Turbo-Cache: hit|miss`.
- Nie cache'ujemy: przekierowań do panelu, 404, odpowiedzi z błędem Solra.
- Viewevents (rozdz. 8) wysyłamy **także przy trafieniu w cache**: rejestracja
  odsłony jest w middleware przed warstwą cache, inaczej statystyki spadną.

### Cache po stronie HTTP

- `ETag` (z klucza cache) i `Last-Modified`, więc powrót na stronę to `304`
  bez treści.
- `Cache-Control: public, max-age=60, stale-while-revalidate=300` dla rekordu,
  krócej dla wyszukiwarki.
- Opcjonalnie mikrocache w Caddy (1–5 s) jako bufor na falę ruchu.

### Pomiary

`oha` na turbo i na Angular SSR, te same adresy, zimny i ciepły cache, wynik
w README. Plan pomiarów i indeksów PostgreSQL: `TODO.md`.

## 10. Wdrożenie

Nowa usługa `turbo` w `docker-compose.yml` stosu `dspace-iplweb`:
wolumin socketu PG, assetstore read-only, sieć z `solr` i `backend`.
Caddy: domena główna → `turbo`, `/server/*` → `backend` (jak dziś),
`panel.<domena>` → `frontend` (Angular). Rola `dspace_turbo` zakładana skryptem
w `postgres/initdb` plus jednorazowo na istniejących bazach.

## 11. Fazy

0. ✅ (2026-12-05) Szkielet: repo, Django, Dockerfile, compose z socketem
   i utwardzonym `pg_hba`, rola read-only, moduł widoczności i metadanych,
   **test parytetu z REST** (wszystkie rekordy, pliki, zbiory, kolekcje
   i metadane publicznych rekordów).
1. ✅ (2026-12-05) Rekord: `/items`, `/entities`, `/full`, handle, custom URL,
   pliki (nowe i legacy), miniatury, viewevents, Scholar, Signposting, cache
   całych stron. Pomiar względem Angulara w `TODO.md`. Otwarte: metadane
   wirtualne encji (reguła wypierania z `TODO.md`), strona „wycofany” bez
   porównania z Angularem, tłumaczenie interfejsu na angielski.
2. ✅ (2026-12-05) Wyszukiwarka (`/search`, parametry `spc.*`, `f.*`,
   `f.dateIssued.min/.max`, `scope`) i przeglądanie (`/browse/<indeks>`,
   `bbm.*`, `value`, `startsWith`) z Solra; fasety i sortowania z konfiguracji
   discovery; HTMX (`hx-boost`) bez wymogu JS; motywy (`docs/motywy.md`).
   Wyniki i kolejność zgodne z REST (`tests/test_szukaj.py`).
2a. ✅ (2026-12-05) Serwer handle (`manage.py serwer_handle`): zamiennik
    serwera CNRI z wtyczką DSpace'a, odpowiedzi bajt w bajt jak CNRI
    (`docs/serwer-handle.md`).
3. Strona główna, lista zbiorów, zbiory, kolekcje, strony info, CMS.
4. Podział turbo/panel: subdomena, Caddy, `dspace.ui.url`, CORS, test
   kompletu tras, wdrożenie na staging.
5. Wygląd z silnika appearance dspace-iplweb (palety, tryb ciemny, kontrast
   AA) i statystyki publiczne.

## 12. Otwarte pytania

- Co anonim widzi dla rekordu wycofanego. REST: 401 (polityki READ zamienione
  na WITHDRAWN_READ), metadane puste. Angular pokazuje stronę „wycofany”
  przez uprawnienie STATUS; do sprawdzenia, co dokładnie (rozdz. 5).
- Nazwy pól `bi_*` w Solrze i dokładny zestaw parametrów URL (rozdz. 6).
- Czy `latestVersion` filtruje wyszukiwarkę w DSpace 10.
- Czy któraś ścieżka logowania (Shibboleth, ORCID) wraca na `dspace.ui.url`
  i musi trafiać do panelu (rozdz. 3).
- Schemat katalogów assetstore (rozdz. 7).
