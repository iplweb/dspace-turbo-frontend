-- Rola DSpace Turbo: tylko odczyt, tylko tabele potrzebne frontendowi.
-- Uruchamia właściciel bazy DSpace'a (zwykle `dspace`). Idempotentny.
--
--   psql -v haslo="$TURBO_DB_PASSWORD" -U dspace -d dspace -f sql/rola_turbo.sql
--
-- Celowo BEZ dostępu do: eperson (e-maile, hasła), registrationdata,
-- subscription, orcid_*, requestitem, workspaceitem, cwf_* (workflow),
-- process, webapp. Nowa tabela potrzebna Turbo = nowy GRANT tutaj.

\set ON_ERROR_STOP on

select 'create role dspace_turbo login'
 where not exists (select 1 from pg_roles where rolname = 'dspace_turbo')
\gexec

alter role dspace_turbo password :'haslo';
alter role dspace_turbo set default_transaction_read_only = on;
alter role dspace_turbo set statement_timeout = '5s';

select format('grant connect on database %I to dspace_turbo', current_database())
\gexec
grant usage on schema public to dspace_turbo;

-- Odbieramy wszystko, potem nadajemy listę: skrypt jest źródłem prawdy.
revoke all on all tables in schema public from dspace_turbo;

grant select on
    dspaceobject,
    site,
    community,
    collection,
    item,
    community2community,
    community2collection,
    collection2item,
    bundle,
    item2bundle,
    bundle2bitstream,
    bitstream,
    bitstreamformatregistry,
    fileextension,
    metadatavalue,
    metadatafieldregistry,
    metadataschemaregistry,
    handle,
    resourcepolicy,
    epersongroup,
    group2groupcache,
    relationship,
    relationship_type,
    entity_type,
    versionhistory,
    versionitem
to dspace_turbo;
