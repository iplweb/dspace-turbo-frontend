-- Indeksy dla dspace-turbo-frontend w bazie DSpace'a (PostgreSQL 13+).
--
-- Uzasadnienie i pomiary: docs/postgresql-profile.md.
--
-- Uruchamia WŁAŚCICIEL bazy (rola dspace), nie dspace_turbo (ta tylko czyta):
--   psql -U dspace -d dspace -f sql/turbo_indeksy.sql
--
-- Idempotentny: IF NOT EXISTS, więc można go puszczać po każdej aktualizacji
-- DSpace'a. CONCURRENTLY nie blokuje zapisów DSpace'a w trakcie budowy, ale
-- nie działa w transakcji: nie uruchamiaj z `psql -1` / `--single-transaction`.
-- Przerwana budowa zostawia indeks INVALID; wtedy DROP INDEX CONCURRENTLY
-- <nazwa> i ponownie ten plik.
--
-- Prefiks turbo_: łatwo znaleźć i usunąć, nie koliduje z migracjami DSpace'a
-- (Flyway nie tworzy indeksów o takich nazwach).

\set ON_ERROR_STOP on

-- 1. Relacje: brakujące indeksy samego DSpace'a.
-- DSpace zakłada relationship_by_left_id_idx i relationship_by_right_id_idx
-- w migracji V7.0_2018.04.16__dspace-entities, ale dopisał je do niej dopiero
-- w marcu 2019 (commit b828e56bb8). Bazy, które wykonały tę migrację wcześniej
-- (wersje deweloperskie DSpace 7, w tym zrzut demo7 używany jako dane
-- przykładowe), nie mają ich do dziś i każde `right_id = X` skanuje całą
-- tabelę relationship. Instalacje od DSpace 7.0 mają je od początku: tam ten
-- krok nic nie robi (IF NOT EXISTS, te same nazwy co w DSpace).
create index concurrently if not exists relationship_by_left_id_idx
    on relationship (left_id);
create index concurrently if not exists relationship_by_right_id_idx
    on relationship (right_id);

-- 2. Polityki READ: częściowy indeks pokrywający.
-- Każdy test widoczności Turbo (rekord, plik, kontener) to
-- `exists (… where dspace_object = X and action_id = 0 and epersongroup_id in
-- (grupy anonima) and daty)`. Bez tego indeksu planner przy wielu obiektach
-- naraz (lista ostatnich, stany wielu rekordów) wybiera skan wszystkich polityk
-- READ do tablicy haszującej. Z indeksem: index-only scan, zero odczytów tabeli.
-- Mniejszy od istniejącego resourcepolicy_object, bo obejmuje tylko READ.
-- Koszt zapisu: tylko przy zmianie polityk READ (deponowanie, embargo, zmiana
-- dostępu) — kilka wpisów na rekord.
create index concurrently if not exists turbo_resourcepolicy_read
    on resourcepolicy (dspace_object, epersongroup_id)
    include (start_date, end_date)
    where action_id = 0;

-- 3. Rekordy według daty zmiany (strona główna: ostatnio dodane/zmienione).
-- Bez indeksu: sortowanie wszystkich rekordów przy każdym chybieniu cache.
-- Koszt zapisu: aktualizacja przy każdej zmianie rekordu (last_modified
-- zmienia się zawsze) — to jedyny indeks z zauważalnym kosztem, ale item to
-- mała tabela (jeden wiersz na rekord).
create index concurrently if not exists turbo_item_last_modified
    on item (last_modified);

-- 4. Custom URL (dspace.customurl), tylko gdy instalacja go używa.
-- Częściowy indeks na wartościach jednego pola: setki kB zamiast setek MB,
-- które zająłby indeks na całym metadatavalue.text_value (i przekroczyłby limit
-- rozmiaru wpisu btree przy długich abstraktach). Numer pola zależy od
-- instalacji, więc polecenie składamy dynamicznie (\gexec wykonuje je poza
-- transakcją, jak wymaga CONCURRENTLY). Turbo musi pytać ze STAŁĄ numeru pola
-- w SQL (planner nie dopasuje indeksu częściowego do podzapytania).
select format(
    'create index concurrently if not exists turbo_metadatavalue_customurl'
    ' on metadatavalue (text_value) where metadata_field_id = %s',
    f.metadata_field_id)
  from metadatafieldregistry f
  join metadataschemaregistry s using (metadata_schema_id)
 where s.short_id = 'dspace' and f.element = 'customurl' and f.qualifier is null
\gexec

-- Statystyki dla nowych indeksów wyrażeń/częściowych.
analyze relationship;
analyze resourcepolicy;
analyze item;
