#!/bin/sh
# Zrzut odpowiedzi w czterech konfiguracjach (bench/parytet_szablonow.py):
#   domyslna — wygląd z panelu, bez wtyczek, wszystkie adresy;
#   motyw    — TURBO_MOTYW=motywy/przyklad;
#   wtyczki  — wszystkie wbudowane wtyczki z ustawieniami, które je pokazują;
#   witryna  — logo, favicon i baner z katalogu witryny, wybór zestawów
#              (wszystkie 16), komunikat systemowy z odliczaniem, wtyczki
#              w drugim wariancie ustawień (bez pytania o zgodę itp.).
# Użycie: bench/parytet_szablonow.sh KATALOG [KATALOG_ADRESOW]
# Bez KATALOG_ADRESOW zbiera adresy sam; z nim używa adresy.json stamtąd.
# Uruchamiać z katalogu drzewa, którego wersję zrzucamy (podglad_pdf wymaga
# make pdfjs).
set -eu
CEL=$1
ADRESY=${2:-}
SKRYPT=$(dirname "$(readlink -f "$0")")/parytet_szablonow.py
SITE=${PARYTET_SITE_DIR:-$HOME/Programowanie/dspace-iplweb/site}
WSZYSTKIE=zgoda_cookies,analityka,cytowania,dane_strukturalne,podglad_pdf,metryki,kanaly,dla_ai,orcid,logowanie,dostepnosc,przyklad
zrzut() {
    nazwa=$1; shift
    opcje=""
    [ -n "$ADRESY" ] && opcje="--adresy $ADRESY/$nazwa/adresy.json"
    env "$@" uv run python "$SKRYPT" zapisz "$CEL/$nazwa" $opcje 2>/dev/null
}
zrzut domyslna TURBO_WTYCZKI=
zrzut motyw TURBO_WTYCZKI= TURBO_MOTYW=motywy/przyklad
zrzut wtyczki TURBO_WTYCZKI=$WSZYSTKIE \
    TURBO_ANALITYKA_MATOMO_URL=https://matomo.example.edu/ TURBO_ANALITYKA_MATOMO_SITE_ID=3 \
    TURBO_ANALITYKA_GA4_ID=G-TEST1234 TURBO_ANALITYKA_PLAUSIBLE_DOMENA=repo.example.edu \
    TURBO_DOSTEPNOSC_SKRYPT=https://cdn.example.com/widget.js \
    TURBO_DOSTEPNOSC_ATRYBUTY='{"data-account": "abc<\/script>"}' \
    TURBO_METRYKI_DIMENSIONS=1 TURBO_METRYKI_ALTMETRIC=1 TURBO_METRYKI_PLUMX=1 \
    TURBO_CYTOWANIA_UCZELNIA="Uczelnia & <Test>"
zrzut witryna TURBO_SITE_DIR="$SITE" TURBO_THEME_PICKER=1 PARYTET_KOMUNIKAT=1 \
    TURBO_WTYCZKI=analityka,dostepnosc,metryki,logowanie,kanaly,orcid \
    TURBO_ANALITYKA_BEZ_ZGODY=1 TURBO_ANALITYKA_GA4_ID=G-TEST1234 \
    TURBO_DOSTEPNOSC_SKRYPT=https://cdn.example.com/widget.js TURBO_DOSTEPNOSC_BEZ_ZGODY=1 \
    TURBO_METRYKI_BEZ_ZGODY=1 TURBO_METRYKI_ALTMETRIC=1 \
    TURBO_LOGOWANIE_REJESTRACJA=0 TURBO_LOGOWANIE_PRZYPOMNIENIE=0 TURBO_ORCID_TYLKO_UWIERZYTELNIONE=1
