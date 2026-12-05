# Profil PostgreSQL dla Turbo (2026-12-05)

Co robi baza, gdy Turbo serwuje strony, które indeksy brakują, i czy opłaca się
denormalizacja. Wynik: **4 indeksy** (`sql/turbo_indeksy.sql`) i **3 poprawki
zapytań w Turbo** (opisane niżej, jeszcze niewdrożone). Matview odrzucony.

> **Korekta (2026-12-06).** Baza demo pochodzi ze zrzutu demo7, który wykonał
> migrację encji DSpace'a w maju 2018, zanim dopisano do niej indeksy
> `relationship_by_left_id_idx` i `relationship_by_right_id_idx` (marzec 2019).
> Pomiary „przed” dla zapytań o relacje (`SQL_RELACJE`, odcisk, powiązania)
> były więc robione na schemacie **bez indeksów, które zwykła instalacja
> DSpace'a ma**. Indeks 1 nie jest dodatkowym indeksem Turbo, tylko
> odtworzeniem brakujących indeksów DSpace'a (pod ich nazwami, `IF NOT
> EXISTS`). Poprawki zapytań Turbo (odcisk bez `or`, limit powiązań w SQL)
> pozostają zasadne, ale ich zysk na zwykłej instalacji jest mniejszy niż w
> tabeli. Pozostałe indeksy (2–4) dotyczą tabel, w których baza demo nie
> odbiega od schematu DSpace'a. Zgłoszenie do DSpace'a (indeks na
> `right_id`) odrzucone po recenzji: DSpace go ma.

## Metoda

- Kopia bazy demo (`pg_dump` z `dspace-iplweb-db-1`, PostgreSQL 17) w
  jednorazowym kontenerze `postgres:17` z `pg_stat_statements`
  (`track_planning = on`). Wspólna baza demo nie była zmieniana.
- Turbo (gunicorn, rola `dspace_turbo`, statystyki wyłączone) wskazane na
  kopię. Przebieg: wszystkie 487 publicznych rekordów (`/items/…` i `/full`),
  wyszukiwania z filtrami, `/browse/*`, `/home`, `/handle/…`.
- **Wariant przeskalowany ×100**, bo demo (518 rekordów) mieści się w kilku
  stronach pamięci i każdy plan jest dobry. Każdy rekord z bundle'ami,
  plikami, metadanymi, politykami, relacjami i handle skopiowany 99 razy;
  relacje łączą kopie w obrębie tej samej „kopii repozytorium”. Dodatkowo
  osoba „gwiazda” (Simmons, Cameron) dostała relacje od wszystkich kopii swoich
  publikacji: **19 000 publikacji**. Na koniec `dspace.customurl` dla każdego
  rekordu (demo go nie ma).

  | | demo | ×100 |
  |---|---|---|
  | item | 518 | 51 800 |
  | metadatavalue | 8 389 | 741 088 (+51 800 custom URL) |
  | resourcepolicy | 1 335 | 122 808 |
  | relationship | 741 | 92 910 |
  | bitstream | 516 | 24 474 |
  | handle | 1 141 | 49 354 |

  To wciąż mała instalacja (duże repozytoria mają miliony wartości metadanych),
  ale wystarczy, żeby pokazać skany całych tabel.
- Liczby: mediana po stronie klienta (psycopg, rola `dspace_turbo`), 60
  rekordów losowych, 3 powtórzenia po rozgrzaniu. Skrypt:
  `scratchpad/profil/bench.py` (poza repo).

## Na demo: wszystko szybkie

Przebieg po wszystkich rekordach demo: średnio 0,05–0,23 ms na zapytanie,
cała strona rekordu ~1,5 ms czasu bazy (8 zapytań). Na danych tej wielkości nie
ma czego optymalizować — dlatego skalowanie.

## Na ×100: wyniki przed i po

„Przed” = schemat DSpace'a bez zmian. „Po” = indeksy z `sql/turbo_indeksy.sql`.

| Zapytanie (funkcja Turbo) | Przed | Po | Uwagi |
|---|---|---|---|
| `SQL_ODCISK`, zwykły rekord | 10,3 ms | 7,2 ms | **przy każdym żądaniu, także trafieniu w cache** |
| `SQL_ODCISK` przepisany (propozycja 1) | 2,7 ms | **0,19 ms** | |
| `SQL_ODCISK` przepisany, osoba z 19 tys. relacji | 3,0 ms | 1,2 ms | |
| `SQL_RELACJE`, zwykły rekord | 2,6 ms | **0,07 ms** | indeks 1 |
| `wczytaj_rekord` (8 zapytań), zwykły rekord | 6,0 ms | 3,3 ms | reszta to planowanie, zob. propozycja 3 |
| `ostatnie_rekordy(60)` (`/home`) | **141 ms** | **2,2 ms** | indeksy 2 i 3 |
| custom URL ze stałą numeru pola | 1,9 ms | **0,06 ms** | indeks 4 + propozycja 3 |
| custom URL obecny (numer pola z podzapytania) | 2,0 ms | 2,1 ms | indeks częściowy nie działa |
| `wczytaj_rekord`, osoba z 19 tys. relacji | 476 ms | 472 ms | **propozycja 2** |
| powiązania jednym SQL (propozycja 2), ta sama osoba | 25 ms | 23 ms | |
| `stan_rekordu`, `skroty_rekordow(20)`, `SQL_PLIKI` | 0,2 / 1,9 / 1,5 ms | bez zmian | `SQL_PLIKI`: 1,15 ms planowania, 0,04 ms wykonania |

Strona rekordu z cache (gunicorn, ×100, indeksy założone, odcisk jeszcze
stary): **8 ms** zamiast 1 ms na demo — prawie cały ten czas to odcisk.

## Indeksy (rekomendowane, `sql/turbo_indeksy.sql`)

Rozmiary na ×100; koszt zapisu dotyczy DSpace'a, bo to on pisze do bazy.

1. **Brakujące indeksy DSpace'a `relationship_by_left_id_idx` i
   `relationship_by_right_id_idx`** (zob. korekta na początku). Pierwotnie
   proponowany `turbo_relationship_right` na `relationship (right_id, type_id)`,
   1,9 MB. DSpace ma tylko `u_constraint (left_id, type_id, right_id)`, więc
   każde `right_id = X` (publikacje osoby, osoby jednostki) skanuje całą tabelę.
   Z indeksem `left_id = X or right_id = X` idzie przez BitmapOr na dwóch
   indeksach. `type_id` na drugim miejscu, bo DSpace szuka relacji po (prawy
   rekord, typ) — korzysta też backend. Koszt: wpis na relację, relacje
   zmieniają się rzadko.
2. **`turbo_resourcepolicy_read` na `resourcepolicy (dspace_object,
   epersongroup_id) include (start_date, end_date) where action_id = 0`**,
   5,5 MB (istniejący `resourcepolicy_object`: 8,4 MB). Pokrywa cały test
   widoczności Turbo (`exists … action_id = 0 and grupa anonima and daty`):
   index-only scan, `Heap Fetches: 0`. Bez niego przy wielu obiektach naraz
   (lista ostatnich) planner haszuje **wszystkie** polityki READ (97 tys.
   wierszy) przy każdym zapytaniu. Koszt: tylko przy zmianie polityk READ.
3. **`turbo_item_last_modified` na `item (last_modified)`**, 0,4 MB. `/home`
   bez niego sortuje wszystkie rekordy. Razem z 2: 141 ms → 2,2 ms.
   Koszt: aktualizacja przy każdej zmianie rekordu, ale `item` ma jeden
   wiersz na rekord.
4. **`turbo_metadatavalue_customurl`** — częściowy na `metadatavalue
   (text_value) where metadata_field_id = <dspace.customurl>`, 0,4 MB przy
   51,8 tys. adresów. Numer pola zależy od instalacji, plik składa polecenie
   przez `\gexec`. Zakładać tylko, gdy instalacja używa custom URL. **Działa
   dopiero z propozycją 3** (stała w SQL zamiast podzapytania).

Plik jest idempotentny (`IF NOT EXISTS`), `CONCURRENTLY` (nie blokuje zapisów
DSpace'a), uruchamia właściciel bazy. Sprawdzony dwukrotnym uruchomieniem na
kopii; wszystkie indeksy `indisvalid`.

## Poprawki w zapytaniach Turbo (do zrobienia w kodzie)

**1. `SQL_ODCISK` (`turbo/rekord.py`): `or` zabija indeksy.**
`r.dspace_object = i.uuid or r.dspace_object in (podzapytanie)` planner
wykonuje jako filtr na skanie **wszystkich** polityk (w kolejności klucza
głównego, 123 tys. wierszy, ~1950 bloków), mimo indeksu `resourcepolicy_object`.
To samo z `r.left_id = i.uuid or r.right_id = i.uuid` bez indeksu 1. Odcisk
liczy się przy każdym żądaniu, także trafieniu w cache, więc to najważniejsza
poprawka. Zamiennik (ta sama semantyka, zmierzony):

```sql
select i.last_modified,
 (select md5(coalesce(string_agg(concat_ws(':', r.policy_id, r.action_id,
         r.epersongroup_id, r.start_date, r.end_date), ',' order by r.policy_id), ''))
    from resourcepolicy r
   where r.dspace_object = any (array(
           select i.uuid
           union all
           select bb.bitstream_id from item2bundle ib
             join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
            where ib.item_id = i.uuid))),
 (select count(*) || ':' || coalesce(max(id), 0) from (
     select r.id from relationship r where r.left_id = i.uuid
     union all
     select r.id from relationship r
      where r.right_id = i.uuid and r.left_id <> i.uuid) x)
from item i where i.uuid = %(uuid)s
```

10,3 ms → 0,19 ms (z indeksem 1). Bez indeksu 1 też pomaga (2,7 ms).

**2. `_powiazania` pobiera skróty wszystkich powiązanych, pokazuje 25.**
`skroty_rekordow` dostaje każdego powiązanego (19 tys. dla osoby-gwiazdy):
stany 19 tys. rekordów (50 ms), metadane 19 tys. rekordów (156 ms), składanie
w Pythonie — razem ~470 ms na stronę osoby, rośnie liniowo z liczbą publikacji.
Propozycja: jedno zapytanie liczy widoczność, liczność i 25 pierwszych w
grupie po stronie bazy, a `skroty_rekordow` dostaje tylko te ≤25 × liczba grup:

```sql
with anonim as (… GRUPY_ANONIMA …),
rel as (
  select rt.leftward_type etykieta, r.right_id inny, r.left_place miejsce
    from relationship r join relationship_type rt on rt.id = r.type_id
   where r.left_id = %(uuid)s
  union all
  select rt.rightward_type, r.left_id, r.right_place
    from relationship r join relationship_type rt on rt.id = r.type_id
   where r.right_id = %(uuid)s and r.left_id <> %(uuid)s),
widoczne as (
  select rel.*, row_number() over (partition by etykieta order by miejsce) nr,
         count(*) over (partition by etykieta) razem
    from rel join item i on i.uuid = rel.inny
   where <stan_rekordu_sql('i') = 'publiczny'>)
select etykieta, inny, razem from widoczne where nr <= 25
```

23 ms + skróty 25–50 rekordów (~2 ms) zamiast ~470 ms. Uwaga przy wdrożeniu:
`union all` po obu stronach zakłada, że rekord nie jest w relacji sam ze sobą
(stąd `left_id <> uuid`), tak jak obecny `or`. Kolejność „miejsca” bierze
`left_place`/`right_place` jak obecny kod.

**3. Planowanie: tyle co wykonanie.** Django z psycopg3 domyślnie wiąże
parametry po stronie klienta, więc każde zapytanie jest planowane od nowa, a
zapytania Turbo są długie: `id_pola(…)` wkleja podzapytanie o numer pola,
`GRUPY_ANONIMA` wkleja union kilka razy. Z `pg_stat_statements` (150 stron
rekordów, ×100): **1364 ms planowania wobec 4957 ms wykonania**, z czego
~3800 ms to stary odcisk — po poprawce 1 planowanie byłoby większe od
wykonania. Przykład `SQL_PLIKI`: plan 1,15 ms, wykonanie 0,04 ms. Dwie
niezależne poprawki:
- numery pól metadanych (i UUID grupy Anonymous) rozwiązać raz na proces i
  wstawić do SQL jako stałe (rejestr pól zmienia się tylko przy zmianie
  schematu metadanych) — krótsze plany i warunek konieczny indeksu 4;
- w `DATABASES["default"]["OPTIONS"]` włączyć `"server_side_binding": True`
  (Django ≥ 4.2 z psycopg3): psycopg przygotowuje zapytanie po 5 wykonaniach
  na połączeniu i dalej nie planuje. Wymaga trwałych połączeń
  (`CONN_MAX_AGE`), bez PgBouncera w trybie transakcyjnym.

## Odrzucone

- **Matview / tabela widoczności** (`turbo_rekord_publiczny`: UUID-y
  publicznych rekordów). Zmierzone: powiązania osoby-gwiazdy 35 → 21 ms,
  zwykłe strony bez zysku (test widoczności z indeksem 2 to index-only scan,
  ułamki ms). Koszt: odświeżanie 34–190 ms przy 52 tys. rekordów, rośnie z
  bazą; Turbo ma rolę tylko do odczytu, więc odświeżać musiałby cron z rolą
  właściciela albo triggery na `resourcepolicy`/`item` (DSpace pisze polityki
  hurtowo, trigger spowalnia jego zapis). Embargo mija o północy bez żadnego
  zapisu w bazie, więc matview i tak potrzebowałby odświeżenia codziennego.
  Nieaktualny matview = treść zastrzeżona widoczna publicznie. Zysk nie
  uzasadnia ryzyka.
- **`resourcepolicy (dspace_object, action_id, epersongroup_id)`** (kandydat
  z TODO). Działa (`/home` 13,9 ms), ale indeks 2 robi to samo lepiej
  (0,47 ms, index-only) i jest mniejszy.
- **`metadatavalue (dspace_object_id, metadata_field_id, place)`** (kandydat z
  TODO). Metadane rekordu idą przez istniejący `metadatavalue_object` w
  ułamku ms (kilka-kilkadziesiąt wierszy na obiekt). `metadatavalue` to
  najczęściej zapisywana tabela DSpace'a — kolejny indeks to koszt przy każdej
  edycji, bez zysku.
- **Indeks `(metadata_field_id, md5(text_value))` dla custom URL.** Działa
  bez zmian w Turbo, ale obejmuje całe `metadatavalue` (5,8 MB tu, setki MB na
  dużej bazie) i jest aktualizowany przy każdej wartości metadanych.
  Częściowy (indeks 4) zajmuje 0,4 MB.

## Przy okazji: duplikaty indeksów w schemacie DSpace'a

Te same kolumny, osobne indeksy (każdy zapis aktualizuje wszystkie):
`item`, `bitstream`, `bundle`, `collection`, `community`, `eperson`,
`epersongroup` mają **trzy** identyczne indeksy na `uuid`
(`*_pkey`, `*_id_unique`, `*_uuid_key`); po dwa: `handle.handle`,
`doi.doi`, `eperson.email`, `entity_type.label`, `cwf_workflowitem.item_id`,
`cwf_in_progress_user (workflowitem_id, user_id)`, `relationship_type`.
To schemat DSpace'a (migracje Flyway), więc Turbo ich nie rusza; do zgłoszenia
upstream albo do świadomej decyzji przy własnym wdrożeniu.

## Czego nie zmierzono

- Zapytań wyszukiwarki i przeglądania po stronie bazy na ×100: UUID-y przychodzą
  z Solra wspólnego stosu, a skopiowane rekordy nie są w indeksie Solra.
  Po stronie bazy listy robią to samo co `skroty_rekordow` (1,9 ms na 20
  rekordów na ×100) — stała liczba zapytań, nie rośnie z wielkością bazy.
- Prawdziwej, dużej bazy produkcyjnej — rozkład (ile relacji, ile plików na
  rekord, ile polityk) może być inny niż kopie demo. Powtórzyć przed
  wdrożeniem: ten sam skrypt na kopii produkcyjnej.
