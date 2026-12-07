# silnik-rust — silnik przed DSpace Turbo (prototyp)

Serwer HTTP w Ruście (tokio + hyper, tokio-postgres + deadpool, redis,
własny klient memcached), który stoi **przed** Turbo (Django + gunicorn)
i sam obsługuje to, co gorące i proste. Python zostaje warstwą renderowania
i prototypowania; silnik woła go przy każdym chybieniu.

```
klient ──► silnik :8350 ──┬─ trafienie w cache strony rekordu  → bajty z Redis/memcached
                          ├─ /signposting/links|linksets[/json]/<uuid> → z bazy (SQL Turbo)
                          ├─ /signposting/* reszta              → REST DSpace'a (jak Turbo)
                          └─ wszystko inne, każde chybienie     → gunicorn (Turbo) bez zmian
```

Najważniejsza zasada: **odpowiedź z silnika ma być taka sama jak z Pythona.**
Gdy silnik nie ma pewności, że odtworzy odpowiedź co do bajtu (nietypowy
nagłówek, brak kontekstu, błąd Redisa, cokolwiek spoza listy niżej), oddaje
żądanie Pythonowi — to zawsze jest poprawne, tylko wolniejsze.

## Co silnik robi sam (ponownie zaimplementowane) i co tego pilnuje

| Kawałek | Odpowiednik w Pythonie | Pilnuje |
|---|---|---|
| Trasy stron rekordów (`/items/<id>`, `/entities/<typ>/<id>`, `/full`, `<id>.<ext>`) | `turbo_site/urls.py` | `strona::testy::trasy`, parytet |
| Klucz cache strony (BLAKE2b-128 z części wg przepisu) | `turbo.cache.cache_strony` + `PRZEPIS_KLUCZA` | `strona::testy::klucz`, parytet (każde trafienie silnika = ten sam klucz co Python) |
| Odcisk rekordu i custom URL (to samo SQL, `str(datetime)` jak w Pythonie) | `rekord.odcisk_rekordu`, `uuid_rekordu` | `baza::testy::data_jak_python`, parytet |
| Język (`dsLanguage`, `Accept-Language` jak `parse_accept_lang_header`) | `turbo/jezyk.py` | `django::testy::jezyki`, parytet (pl/en/de, ciasteczko) |
| Tryb jasny/ciemny, zestaw z `turboTheme`, komunikat (z odliczaniem), data w strefie | `wyglad.klucz_cache`, `alert.klucz_cache` | parytet (ciasteczko `dsColorScheme`, aktywny komunikat w bazie testowej) |
| Format wpisu (nagłówek `>BBHIII`, br/gzip/surowa) i wybór kodowania | `cache.odpowiedz_z_wpisu`, `akceptowane` | `django::testy::kodowania`, parytet (br/gzip/identity/`gzip;q=0`) |
| ETag/304 (`If-None-Match`, słaby/mocny, `*`) | `get_conditional_response` | `django::testy::etagi`, parytet (`inm*`) |
| Nagłówki middleware: Content-Length, Vary, Content-Language, Security | Common/Jezyk/GZip/SecurityMiddleware | parytet (porównanie wszystkich nagłówków) |
| `ALLOWED_HOSTS` (zły Host → Python, który odpowie 400) | `HttpRequest.get_host` | `django::testy::hosty`, parytet (`zly-host`) |
| Odsłony (viewevents, XSRF, kolejka 500, 2 wysyłające; bez HEAD, 304, prefetch) | `rest.zarejestruj_odslone`, `strona_rekordu` | parytet: atrapy REST-u zapisują odsłony obu stron i porównują (cel, IP, agent, referer) |
| Signposting z bazy (`links`, `linksets`, `linksets/json`) | `turbo/signposting.py`, `views_signposting.py` | parytet trójstronny: silnik vs Turbo vs REST DSpace'a |
| Reguły Signpostingu: metoda, `Origin`, `Accept` (`MediaType` Django), plik w kilku pakietach, tryb | `views_signposting.py` | `django::testy::accept`, parytet (12 kombinacji × 31 adresów) |
| Przekazanie reszty `/signposting/*` do REST-u (nagłówki, sklejone `Vary`, gzip strumienia) | `views_signposting.do_rest` | parytet trójstronny |

Nie zaimplementowane (zawsze Python): wszystkie inne strony, chybienia cache,
format wtyczki (`Accept: text/markdown`, `/items/<id>.md`), `If-Match`
i `If-Unmodified-Since` (412), nagłówki powtórzone albo nie-ASCII, adresy
ze znakami, które Django escape'uje, cytowane ciasteczka z `\`, wartości q,
które `float()` Pythona czytałby inaczej.

## Kontrakt klucza cache (`/__turbo__/silnik/przepis`)

Większość części klucza silnik liczy sam (adres, język, HX-Request, tryb
z ciasteczka, data, odcisk z bazy). Kilka zna tylko Python — wersja
szablonów (`TURBO_WERSJA_WYGLADU`), wersja wyglądu po walidacji motywu
z panelu, wersja komunikatu po `nh3.clean`, ustawienia. Python podaje je
w `GET /__turbo__/silnik/przepis` (`turbo/silnik.py`, JSON bez sekretów),
silnik pobiera go co 5 s w tle (`TURBO_SILNIK_KONTEKST_CO`).

- **Wspólny z silnik-go**: pola `wersja` (kontraktu), `cache`,
  `widok_rekordu`, `wersja_wygladu`, `fonty`, `jezyki` (`[kod, LANGUAGE_CODE]`),
  `jezyk_domyslny`, `wyglad`, `zestawy`, `komunikat` (`wersja`,
  `odliczanie_do`), `strefa`, `dozwolone_hosty`, `publiczny_url`,
  `naglowki_bezpieczenstwa` (policzone przez sam SecurityMiddleware),
  `statystyki`, `spekulacje`, `formaty`, `signposting`. Oba silniki mogą
  stać przed jednym Pythonem.
- **Dodatkowo dla silnik-rust** (Go je pomija):
  - `przepis` — nazwy części klucza w kolejności (`cache.PRZEPIS_KLUCZA`;
    `cache_strony` składa klucz z tej samej listy, więc nie da się ich
    rozjechać po cichu). Nieznana nazwa w przepisie = silnik oddaje strony
    rekordów Pythonowi, aż ktoś go nauczy nowej części.
  - `sql` — teksty zapytań Turbo (odcisk, custom URL, Signposting, plik
    w kilku pakietach) w stylu psycopg; silnik zamienia `%(nazwa)s` na `$n`
    i przygotowuje je na swoich połączeniach. Jedno źródło SQL-a.
  - `formaty_rekordu`, `signposting.pola`, `signposting.relacja`.
- Przepis starszy niż 30 s (Python milczy) albo w innej `wersja` = silnik
  nie serwuje nic sam.
- Opóźnienie: komunikat/wygląd z panelu silnik widzi najwyżej ~5 s później
  niż Python (który sam cache'uje je 30 s). Odcisk rekordu i data liczone
  przy każdym żądaniu, więc zmiana rekordu = nowy klucz od razu, jak w Pythonie.

## Znane różnice

- **304 bez `Content-Length`**: hyper nie wysyła `Content-Length` przy 304
  (RFC 9110 §8.6/15.4.5 — wolno tylko długość, jaką miałaby 200),
  gunicorn/Django wysyłają `Content-Length: 0`. Bez obejścia w hyper; parytet
  liczy to jako znaną różnicę.
- Nagłówki niezależne od treści: silnik nie wysyła `Server: gunicorn`
  ani `Connection: close` (trzyma keep-alive).
- Odpowiedzi kompresowane gzipem w locie (Signposting z REST-u) mają w Django
  losową nazwę pliku w nagłówku gzip (ochrona przed BREACH) — długość różni
  się w każdej odpowiedzi także w samym Pythonie; treść po rozpakowaniu ta sama.
- Gałęzie, których baza testowa nie ma (rekord wycofany/nieodkrywalny,
  custom URL, ≥10 plików, plik w kilku pakietach, odliczanie komunikatu,
  `TURBO_THEME_PICKER`), są zaimplementowane, ale parytet ich nie przeszedł.

## Uruchomienie

```bash
cd silnik-rust
systemd-run --user --scope -q --slice=pytest.slice -p MemoryMax=6G -- cargo build --release -j 8
cd ..
# Turbo za silnikiem: TURBO_UFAJ_X_FORWARDED_FOR=1 (silnik podaje IP klienta)
TURBO_CACHE_URL=redis://127.0.0.1:6379/0 TURBO_UFAJ_X_FORWARDED_FOR=1 \
  uv run --env-file .env gunicorn turbo_site.wsgi -w 8 -b 127.0.0.1:8351
# silnik (te same zmienne bazy, REST-u i cache z .env)
set -a; . ./.env; set +a
TURBO_CACHE_URL=redis://127.0.0.1:6379/0 TURBO_SILNIK_PYTHON=http://127.0.0.1:8351 \
  TURBO_SILNIK_ADRES=127.0.0.1:8350 silnik-rust/target/release/turbo-silnik
```

Zmienne silnika: `TURBO_SILNIK_ADRES` (nasłuch), `TURBO_SILNIK_PYTHON`
(gunicorn), `TURBO_SILNIK_UFAJ_XFF` (1 = silnik za proxy, ufa
X-Forwarded-For klienta), `TURBO_SILNIK_POLACZENIA` (pula bazy, 16),
`TURBO_SILNIK_KONTEKST_CO` (s), `TURBO_SILNIK_LOG` (np. `debug` pokazuje,
dlaczego żądanie poszło do Pythona); z `.env` Turbo: `DSPACE_DB_*`,
`DSPACE_REST_URL`, `TURBO_CACHE_URL` (`redis://`, `memcached://` z jednym
serwerem).

### Parytet

```bash
silnik-rust/stanowisko.sh atrapy                      # atrapy REST-u :8362/:8363
silnik-rust/stanowisko.sh python-sam redis://127.0.0.1:8360/0 4   # Turbo samo :8352
silnik-rust/stanowisko.sh python-za  redis://127.0.0.1:8360/0 4   # Turbo za silnikiem :8351
silnik-rust/stanowisko.sh silnik     redis://127.0.0.1:8360/0     # :8350
set -a; . ./.env; set +a
.venv/bin/python -I silnik-rust/parytet/parytet.py --rekordy 12 \
    --oproznij "docker exec silnik-rust-redis redis-cli FLUSHALL >/dev/null"
silnik-rust/stanowisko.sh stop
```

Atrapy REST-u zapisują odsłony (nic nie trafia do statystyk DSpace'a)
i przekazują resztę do prawdziwego REST-u.

### Pomiary

`silnik-rust/pomiar/pomiar.sh [ab|robot]` — każdy pomiar pod wspólną
blokadą, na cichej maszynie (`pomiar/ab.sh`). Wyniki w `pomiar/wyniki/`.
