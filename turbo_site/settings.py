"""Ustawienia DSpace Turbo.

Wszystko przychodzi ze zmiennych środowiskowych. Turbo nie ma własnych tabel:
czyta bazę DSpace'a rolą tylko do odczytu, więc nie ma tu auth, sesji ani
migracji.
"""

import os
import re
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _env(nazwa, domyslna=None):
    return os.environ.get(nazwa, domyslna)


def _lista(nazwa, domyslna):
    return [x.strip() for x in _env(nazwa, domyslna).split(",") if x.strip()]


SECRET_KEY = _env("TURBO_SECRET_KEY", "dev-tylko-lokalnie-nie-na-produkcje")
DEBUG = _env("TURBO_DEBUG", "0") == "1"
ALLOWED_HOSTS = _lista("TURBO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "turbo",
]

# Wtyczki (turbo/wtyczki.py, docs/plugins.md): nazwy z wtyczki/ albo ścieżki
# do katalogu wtyczki lub katalogu z wtyczkami. Pusto = Turbo bez dodatków.
from turbo import wtyczki as _wtyczki

TURBO_WTYCZKI = _wtyczki.wczytaj(_lista("TURBO_WTYCZKI", ""), BASE_DIR)
INSTALLED_APPS += [w.modul for w in TURBO_WTYCZKI]

MIDDLEWARE = [
    "turbo.adres.AdresPublicznyMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "turbo.jezyk.JezykMiddleware",
    "django.middleware.common.CommonMiddleware",
]

# Adresy Angulara mają/nie mają końcowego "/" po swojemu — nie dopisujemy.
APPEND_SLASH = False

ROOT_URLCONF = "turbo_site.urls"
WSGI_APPLICATION = "turbo_site.wsgi.application"

# Motyw: katalog z templates/ (podmienia dowolny szablon Turbo, zwykle
# turbo/motyw.css, turbo/_naglowek.html, turbo/_stopka.html, turbo/_glowa.html)
# i static/ (logo, fonty). Instrukcja: docs/themes.md.
TURBO_MOTYW = (
    (BASE_DIR / _env("TURBO_MOTYW")).resolve() if _env("TURBO_MOTYW") else None
)


def _wersja_wygladu():
    """Skrót plików motywu i szablonów: zmiana wyglądu = nowe klucze cache."""
    import hashlib

    skrot = hashlib.blake2b(digest_size=8)
    katalogi = [BASE_DIR / "turbo" / "templates", BASE_DIR / "templates"]
    if TURBO_MOTYW:
        katalogi.append(TURBO_MOTYW)
    # Zestaw wtyczek i ich pliki (szablony, kod): inne wtyczki = inne klucze.
    katalogi += [w.katalog for w in TURBO_WTYCZKI]
    for katalog in katalogi:
        for plik in sorted(Path(katalog).rglob("*")):
            # __pycache__ powstaje przy imporcie wtyczki: workery liczyłyby różnie.
            if plik.is_file() and "__pycache__" not in plik.parts:
                s = plik.stat()
                skrot.update(f"{plik}:{s.st_mtime_ns}:{s.st_size}".encode())
    return skrot.hexdigest()


TURBO_WERSJA_WYGLADU = _wersja_wygladu()

# Szablony w Jinja2 (turbo/jinja2_env.py): motyw, templates/, szablony Turbo,
# a za nimi szablony włączonych wtyczek.
TEMPLATES = [
    {
        "NAME": "jinja2",
        "BACKEND": "turbo.jinja2_env.Jinja2",
        "DIRS": ([TURBO_MOTYW / "templates"] if TURBO_MOTYW else [])
        + [BASE_DIR / "templates", BASE_DIR / "turbo" / "templates"],
        "APP_DIRS": False,
        "OPTIONS": {
            "environment": "turbo.jinja2_env.environment",
            "context_processors": ["turbo.context_processors.turbo"],
        },
    }
]


def _prog_przygotowania():
    prog = _env("TURBO_DB_PREPARE_THRESHOLD", "5")
    return None if prog in ("", "off") else int(prog)


# Baza DSpace'a. DSPACE_DB_HOST może być katalogiem z Unix socketem
# (np. /var/run/postgresql) — libpq rozpoznaje go po "/" na początku.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": _env("DSPACE_DB_HOST", "/var/run/postgresql"),
        "PORT": _env("DSPACE_DB_PORT", "5432"),
        "NAME": _env("DSPACE_DB_NAME", "dspace"),
        "USER": _env("DSPACE_DB_USER", "dspace_turbo"),
        "PASSWORD": _env("DSPACE_DB_PASSWORD", ""),
        "CONN_MAX_AGE": 600,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {
            # Druga linia obrony obok ALTER ROLE ... default_transaction_read_only:
            # nawet gdyby rola miała prawa zapisu, sesja Turbo ich nie użyje.
            "options": "-c default_transaction_read_only=on",
            # Parametry wiązane po stronie serwera (warunek przygotowanych zapytań).
            "server_side_binding": True,
            # Przygotowane zapytania: psycopg przygotowuje zapytanie po 5
            # wykonaniach na połączeniu i baza dalej go nie planuje. Django
            # domyślnie daje prepare_threshold=None (nic nie jest przygotowane),
            # a planowanie strony rekordu kosztowało ~2,2 ms na ~1 ms wykonania
            # (docs/postgresql-profile.md). Wymaga trwałych połączeń
            # (CONN_MAX_AGE); "off" wyłącza (np. PgBouncer w trybie transakcji).
            "prepare_threshold": _prog_przygotowania(),
        },
    }
}

# REST DSpace'a: tylko przekierowania na treść plików, viewevents, Signposting
# i test parytetu. Nigdy do renderowania strony.
DSPACE_REST_URL = _env("DSPACE_REST_URL", "http://backend:8080/server").rstrip("/")
DSPACE_SOLR_URL = _env("DSPACE_SOLR_URL", "http://solr:8983/solr").rstrip("/")

# Pola ukryte przed anonimem w całości (metadata.hide.* w dspace.cfg/local.cfg).
# Muszą się zgadzać z konfiguracją DSpace'a — pilnuje tego test parytetu.
DSPACE_UKRYTE_POLA = _lista(
    "DSPACE_HIDDEN_FIELDS", "dc.description.provenance,person.email"
)

# webui.supported.locales i default.locale z konfiguracji DSpace'a. Pusta lista
# obsługiwanych = tylko domyślny (jak I18nUtil.getSupportedLocales).
DSPACE_JEZYK_DOMYSLNY = _env("DSPACE_DEFAULT_LOCALE", "en")
DSPACE_JEZYKI = _lista("DSPACE_SUPPORTED_LOCALES", "") or [DSPACE_JEZYK_DOMYSLNY]

# Języki interfejsu, jak languages w konfiguracji dspace-angular: kody Angulara
# (en, pl, pt-BR, ...), pierwszy jest domyślny. Wybór: turbo/jezyk.py.
TURBO_LANGUAGES = _lista("TURBO_LANGUAGES", "en,pl")
LANGUAGE_CODE = TURBO_LANGUAGES[0]


def _nazwa_jezyka(kod):
    from django.conf.locale import LANG_INFO

    info = LANG_INFO.get(kod.lower()) or LANG_INFO.get(kod.split("-")[0].lower())
    nazwa = info.get("name_local", kod) if info else kod
    return nazwa[:1].upper() + nazwa[1:]


LANGUAGES = [(kod, _nazwa_jezyka(kod)) for kod in TURBO_LANGUAGES]
# Tłumaczenia motywu (jego locale/) mają pierwszeństwo przed tłumaczeniami Turbo.
LOCALE_PATHS = [
    *(
        [TURBO_MOTYW / "locale"]
        if TURBO_MOTYW and (TURBO_MOTYW / "locale").is_dir()
        else []
    ),
    BASE_DIR / "locale",
]
# Ta sama strefa co backend DSpace'a (TZ jego kontenera): według niej mijają
# embarga i kończy się dostęp (turbo.widocznosc.DZIS).
TIME_ZONE = _env("TURBO_TIME_ZONE", "Europe/Warsaw")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = _env("TURBO_STATIC_ROOT", str(BASE_DIR / "staticroot"))
STATICFILES_DIRS = (
    [TURBO_MOTYW / "static"]
    if TURBO_MOTYW and (TURBO_MOTYW / "static").is_dir()
    else []
)
# WhiteNoise serwuje też prosto z katalogów (motyw podmontowany po buildzie
# obrazu nie wymaga collectstatic). Nazwy plików Turbo mają wersję, więc
# cache przeglądarki może być długi.
WHITENOISE_USE_FINDERS = True
WHITENOISE_MAX_AGE = 86400

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"konsola": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["konsola"], "level": _env("TURBO_LOG_LEVEL", "INFO")},
    # httpx loguje każde żądanie na INFO (Signposting, viewevents).
    "loggers": {"httpx": {"level": "WARNING"}},
}

# --- Turbo -------------------------------------------------------------------

TURBO_NAZWA = _env("TURBO_NAZWA", "Repozytorium")
# Angular (logowanie, deponowanie, administracja). Bez końcowego "/".
TURBO_PANEL_URL = _env("TURBO_PANEL_URL", "http://panel.localhost").rstrip("/")
# Publiczny adres Turbo (https://repozytorium.example.edu): adresy bezwzględne
# (canonical, mapa witryny, JSON-LD) z niego, nie z nagłówka Host (turbo/adres.py).
TURBO_PUBLIC_URL = _env("TURBO_PUBLIC_URL", "").rstrip("/")
if TURBO_PUBLIC_URL:
    if not re.fullmatch(r"https?://[^/\s]+", TURBO_PUBLIC_URL):
        raise ImproperlyConfigured(
            f"TURBO_PUBLIC_URL={TURBO_PUBLIC_URL!r}: tylko schemat i domena, "
            "np. https://repozytorium.example.edu"
        )
    ALLOWED_HOSTS = [*ALLOWED_HOSTS, TURBO_PUBLIC_URL.split("://", 1)[1].split(":")[0]]
# REST widziany z przeglądarki (pobieranie plików). DSPACE_REST_URL to adres
# wewnętrzny, z sieci dockerowej.
DSPACE_REST_PUBLIC_URL = _env("DSPACE_REST_PUBLIC_URL", DSPACE_REST_URL).rstrip("/")
# Assetstore zamontowany tylko do odczytu (miniatury z dysku). Puste = przez REST.
DSPACE_ASSETSTORE_DIR = _env("DSPACE_ASSETSTORE_DIR", "")
# Odsłony do statystyk DSpace'a (viewevents).
TURBO_STATYSTYKI = _env("TURBO_STATYSTYKI", "1") == "1"
# Speculation Rules (turbo/spekulacje.py): kiedy przeglądarka renderuje
# następną stronę z wyprzedzeniem — "moderate" (najechanie na link),
# "conservative" (wciśnięcie), "eager"; "0" wyłącza.
TURBO_SPEKULACJE = _env("TURBO_SPEKULACJE", "moderate")
if TURBO_SPEKULACJE == "0":
    TURBO_SPEKULACJE = ""
# Ufaj X-Forwarded-For (tylko za własnym proxy, np. Caddy).
TURBO_UFAJ_X_FORWARDED_FOR = _env("TURBO_UFAJ_X_FORWARDED_FOR", "0") == "1"
# Wygląd (turbo/wyglad, docs/appearance.md): "panel" = pole Site
# dspace.cms.theme z edytora wyglądu w panelu, id gotowego zestawu (dspace,
# night, minimal, ...) albo "file" = TURBO_APPEARANCE_FILE (JSON jak
# dspace.cms.theme: preset + nadpisania; zapisuje go make web-configure).
# Motyw z appearance.json: bez TURBO_APPEARANCE i TURBO_APPEARANCE_FILE
# wygląd z tego pliku (inaczej panel DSpace'a albo appearance.json Turbo).
_WYGLAD_MOTYWU = (
    TURBO_MOTYW / "appearance.json"
    if TURBO_MOTYW and (TURBO_MOTYW / "appearance.json").is_file()
    else None
)
TURBO_APPEARANCE = _env("TURBO_APPEARANCE", "file" if _WYGLAD_MOTYWU else "panel")
TURBO_APPEARANCE_FILE = str(
    (
        BASE_DIR / _env("TURBO_APPEARANCE_FILE", _WYGLAD_MOTYWU or "appearance.json")
    ).resolve()
)
# Katalog witryny dspace-iplweb (logo, favicon, baner w branding/), tylko do
# odczytu; ten sam, który montuje frontend Angulara.
TURBO_SITE_DIR = (
    str((BASE_DIR / _env("TURBO_SITE_DIR")).resolve()) if _env("TURBO_SITE_DIR") else ""
)
# Zapisywalny katalog na mniejsze warianty banera, logo i favicony
# (turbo/obrazy.py); katalog witryny jest tylko do odczytu. Puste = oryginały.
TURBO_MEDIA_CACHE_DIR = str(
    (BASE_DIR / _env("TURBO_MEDIA_CACHE_DIR", "media-cache")).resolve()
    if _env("TURBO_MEDIA_CACHE_DIR", "media-cache")
    else ""
)


def _liczba(nazwa, domyslna):
    """Liczba >= 0 ze zmiennej; zła wartość nie blokuje startu (domyślna)."""
    tekst = _env(nazwa, str(domyslna)).strip()
    try:
        wartosc = int(tekst)
    except ValueError:
        wartosc = -1
    if wartosc < 0:
        import logging

        logging.getLogger("turbo").warning(
            "%s=%r to nie liczba >= 0, używam %s", nazwa, tekst, domyslna
        )
        return domyslna
    return wartosc


# Strona główna: ile aktualności i ostatnich rekordów (homePage.news.pageSize
# i homePage.recentSubmissions.pageSize w Angularze; 0 = bez bloku) oraz zbiorów
# na stronę listy zbiorów (homePage.topLevelCommunityList.pageSize).
TURBO_HOME_NEWS = _liczba("TURBO_HOME_NEWS", 5)
TURBO_HOME_RECENT = _liczba("TURBO_HOME_RECENT", 5)
TURBO_HOME_COMMUNITIES = _liczba("TURBO_HOME_COMMUNITIES", 5) or 5
# Czcionki z ustawień wyglądu; 0 = systemowe (własne czcionki daje motyw
# w turbo/motyw.css), bez pobierania plików czcionek.
TURBO_APPEARANCE_FONTS = _env("TURBO_APPEARANCE_FONTS", "1") == "1"
# Wybór zestawu przez odwiedzających (do pokazów), domyślnie wyłączony.
TURBO_THEME_PICKER = _env("TURBO_THEME_PICKER", "0") == "1"
# Cache całych stron (turbo/cache.py).
TURBO_CACHE = _env("TURBO_CACHE", "1") == "1"

# Wspólny cache workerów: redis://host:port/n albo memcached://host:port.
# Strony idą do niego bez pickle (turbo/magazyn.py), drobne wartości
# (słowniki, komunikat, wygląd) przez cache Django.
TURBO_CACHE_URL = _env("TURBO_CACHE_URL", "")
# Jakość Brotli stron zapisywanych w cache (kompresja raz, przy chybieniu).
# Strona rekordu 64 KB: 8 → 16,0 KB w 0,8 ms (gzip 17,2 KB, też 0,8 ms);
# 11 → 14,8 KB, ale 36 ms przy każdym chybieniu (bench/README.md).
TURBO_CACHE_BROTLI = min(_liczba("TURBO_CACHE_BROTLI", 8), 11)

if TURBO_CACHE_URL.startswith("memcached://"):
    CACHES = {
        "default": {
            "BACKEND": "turbo.magazyn.PyMemcacheTrwaly",
            "LOCATION": TURBO_CACHE_URL.removeprefix("memcached://").split(","),
            "OPTIONS": {"no_delay": True, "use_pooling": True},
        }
    }
elif TURBO_CACHE_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": TURBO_CACHE_URL,
        }
    }
else:
    # Tylko dev: każdy worker gunicorna ma wtedy własny cache.
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "OPTIONS": {"MAX_ENTRIES": 5000},
        }
    }

# --- serwer handle (manage.py serwer_handle) -----------------------------------
# Zamiennik serwera CNRI z wtyczką DSpace'a: docs/handle-server.md.
# Katalog serwera handle (privkey.bin, siteinfo.json) — ten sam co dla CNRI.
TURBO_HANDLE_KATALOG = _env("TURBO_HANDLE_DIR", "/dspace/handle-server")
# dspace.ui.url: handle wskazuje na <adres>/handle/<prefiks>/<n>.
DSPACE_UI_URL = _env("DSPACE_UI_URL", TURBO_PANEL_URL).rstrip("/")
# handle.prefix i handle.additional.prefixes DSpace'a.
DSPACE_HANDLE_PREFIKSY = [
    p.strip()
    for p in [_env("DSPACE_HANDLE_PREFIX", "123456789")]
    + _env("DSPACE_HANDLE_ADDITIONAL_PREFIXES", "").split(",")
    if p.strip()
]
TURBO_HANDLE_ADRES = _env("TURBO_HANDLE_BIND", "0.0.0.0")
TURBO_HANDLE_PORT = int(_env("TURBO_HANDLE_PORT", "2641"))
TURBO_HANDLE_PORT_HTTP = int(_env("TURBO_HANDLE_HTTP_PORT", "8000"))

# --- statystyki odsłon (/statistics/...) -------------------------------------
# Odpowiedniki konfiguracji DSpace'a; wartości domyślne jak w DSpace 10.
# usage-statistics.authorization.admin.usage: True = statystyki tylko dla
# administratorów, Turbo odsyła /statistics/... do panelu.
DSPACE_STATYSTYKI_TYLKO_ADMIN = _env("DSPACE_USAGE_STATISTICS_ADMIN_ONLY", "0") == "1"
# solr.multicorePrefix + "statistics"
DSPACE_SOLR_STATISTICS_CORE = _env("DSPACE_SOLR_STATISTICS_CORE", "statistics")
# solr-statistics.query.filter.isBot i .bundles
DSPACE_STATYSTYKI_BEZ_BOTOW = _env("DSPACE_STATISTICS_FILTER_BOTS", "1") == "1"
DSPACE_STATYSTYKI_PAKIETY = _lista("DSPACE_STATISTICS_FILTER_BUNDLES", "ORIGINAL")
# usage-statistics.startDateInterval / endDateInterval (miesiące)
DSPACE_STATYSTYKI_MIESIACE_OD = int(_env("DSPACE_STATISTICS_START_INTERVAL", "-6"))
DSPACE_STATYSTYKI_MIESIACE_DO = int(_env("DSPACE_STATISTICS_END_INTERVAL", "+1"))
# usage-statistics.topCountriesLimit / topCitiesLimit / topItemsLimit
DSPACE_STATYSTYKI_KRAJE = int(_env("DSPACE_STATISTICS_TOP_COUNTRIES", "100"))
DSPACE_STATYSTYKI_MIASTA = int(_env("DSPACE_STATISTICS_TOP_CITIES", "100"))
DSPACE_STATYSTYKI_REKORDY = int(_env("DSPACE_STATISTICS_TOP_ITEMS", "10"))

# --- wersje rekordów -----------------------------------------------------------
# versioning.item.history.view.admin: True = historia wersji tylko dla
# administratorów (Turbo jej nie pokazuje, /items/version/<id> idzie do panelu).
DSPACE_WERSJE_TYLKO_ADMIN = _env("DSPACE_VERSION_HISTORY_ADMIN_ONLY", "0") == "1"
# Strona rekordu: "json" — jedno zapytanie, treść rekordu jako JSON z bazy;
# "wiersze" — osobne zapytania (ten sam wynik; do porównań, turbo/rekord.py).
TURBO_REKORD_SQL = _env("TURBO_REKORD_SQL", "json")
if TURBO_REKORD_SQL not in ("json", "wiersze"):
    raise ImproperlyConfigured("TURBO_REKORD_SQL: json albo wiersze")

# --- wtyczki -------------------------------------------------------------------
# Ustawienia z USTAWIENIA każdej włączonej wtyczki: wartość z .env albo domyślna.
globals().update(_wtyczki.ustawienia(TURBO_WTYCZKI, os.environ, set(globals())))

# --- Signposting ---------------------------------------------------------------
# Nagłówek Link stron rekordów (turbo/signposting.py): "baza" (domyślnie, bez
# REST-a), "rest" (GET /server/signposting/links/<uuid>, do porównań i gdy
# signposting.xml DSpace'a jest zmieniony) albo "0" (signposting.enabled=false).
TURBO_SIGNPOSTING = _env("TURBO_SIGNPOSTING", "baza")
if TURBO_SIGNPOSTING not in ("baza", "rest", "0"):
    raise ImproperlyConfigured("TURBO_SIGNPOSTING: baza, rest albo 0")
# signposting.cfg DSpace'a
DSPACE_SIGNPOSTING_PATH = _env("DSPACE_SIGNPOSTING_PATH", "signposting")
DSPACE_SIGNPOSTING_LIMIT_PLIKOW = int(
    _env("DSPACE_SIGNPOSTING_ITEM_BITSTREAMS_LIMIT", "10")
)
DSPACE_SIGNPOSTING_DESCRIBEDBY_MIME = _env(
    "DSPACE_SIGNPOSTING_DESCRIBEDBY_MIME_TYPE", "application/vnd.datacite.datacite+xml"
)
DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE = _env(
    "DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE", ""
)
# Własna mapa dc.type → schema.org (plik .properties jak
# config/crosswalks/signposting/mapConverter-dspace-to-schema-org-uri.properties);
# pusto = mapa z DSpace'a 10 wbudowana w Turbo.
DSPACE_SIGNPOSTING_TYPE_MAP = _env("DSPACE_SIGNPOSTING_TYPE_MAP", "")
