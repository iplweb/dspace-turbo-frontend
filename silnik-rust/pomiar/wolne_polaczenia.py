"""Ile połączeń z bazą DSpace'a jest jeszcze wolnych (max_connections - zajęte)."""

import os

import psycopg

try:
    c = psycopg.connect(
        host=os.environ["DSPACE_DB_HOST"],
        port=os.environ.get("DSPACE_DB_PORT", "5432"),
        user=os.environ["DSPACE_DB_USER"],
        password=os.environ["DSPACE_DB_PASSWORD"],
        dbname=os.environ.get("DSPACE_DB_NAME", "dspace"),
    )
except psycopg.OperationalError:
    # „remaining connection slots are reserved…”: zero wolnych.
    print(0)
    raise SystemExit(0)
maks = int(c.execute("show max_connections").fetchone()[0])
zarezerwowane = int(c.execute("show superuser_reserved_connections").fetchone()[0])
zajete = c.execute("select count(*) from pg_stat_activity").fetchone()[0]
print(maks - zarezerwowane - zajete)
