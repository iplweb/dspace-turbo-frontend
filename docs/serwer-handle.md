# Serwer handle Turbo

Zamiennik serwera CNRI Handle.Net (Java) z wtyczką DSpace'a
`org.dspace.handle.HandlePlugin`, czyli usługi `handle` stosu dspace-iplweb.
Rozwiązuje handle repozytorium dla całego świata (`hdl.handle.net/<prefiks>/<n>`).

    uv run python manage.py serwer_handle

Jeden proces asyncio obsługuje to, co ogłasza rekord site: protokół Handle po
UDP i TCP (2641) oraz HTTP (8000: wiadomości binarne, JSON `/api/handles/…`,
przekierowanie `/<handle>`).

## Zgodność

Odpowiedzi są identyczne bajt w bajt z serwerem CNRI 9.3.2 (ten sam katalog
kluczy, ta sama baza), razem z podpisem RSA:

- `tests/test_handle_parytet.py`: 52 scenariusze po UDP i TCP (istniejący,
  nieznany, obcy prefiks, `0.NA/…`, filtry typów i indeksów, skrót żądania,
  podpis, wersje protokołu 2.1–2.11, sesje, UTF-8) oraz site info. Wymaga
  działającego serwera CNRI: `TURBO_HANDLE_WZORZEC=host:port`
  i `TURBO_HANDLE_TURBO=host:port`.
- `tests/test_handle_protokol.py`: te same odpowiedzi zapisane z CNRI, bez sieci.
- Ręcznie sprawdzone: biblioteka CNRI (`net.handle.hdllib.HandleResolver`)
  rozwiązuje przez Turbo po UDP, TCP i HTTP i weryfikuje podpisy; JSON
  `/api/handles/…` i przekierowanie identyczne jak w CNRI.

Odtworzone zachowania serwera CNRI z wtyczką DSpace'a:

| Przypadek | Odpowiedź |
|---|---|
| handle jest w tabeli `handle` | RC 1, jedna wartość URL: indeks 100, TTL 100, `<DSPACE_UI_URL>/handle/<handle>` |
| nasz prefiks, brak handle | RC 100 |
| obcy prefiks (także `0.NA/…`) | RC 301 „That prefix doesn't live here” |
| filtry typów/indeksów | ignorowane (wtyczka też ignoruje) |
| identyfikator sesji ≠ 0 | RC 500 (sesji nie zestawiamy) |
| operacje administracyjne | RC 5: **różnica**, CNRI prosi o uwierzytelnienie; wtyczka DSpace'a i tak nie zapisuje |

## Wydajność (2026-12-05, demo, UDP)

| | CNRI | Turbo |
|---|---|---|
| 1 żądanie naraz | ~3 200 odp/s, p50 0,3 ms | ~7 800 odp/s, p50 0,1 ms |
| 32 naraz | 70–90 odp/s, 13–18% bez odpowiedzi | ~67 000 odp/s, 0 zgubionych |
| 32 naraz, z podpisem | ~70 odp/s | ~5 700 odp/s (RSA, jeden rdzeń) |
| Pamięć | ~990 MB | ~70 MB |

Turbo: zapytanie po indeksie `handle`, wynik w cache w pamięci (trafienia 5 min,
braki 10 s, więc nowy handle działa najpóźniej po 10 s), stała pula połączeń.
CNRI było w kontenerze, Turbo na hoście. Załamanie CNRI pod równoległym
ruchem jest do zbadania osobno (na sekwencyjnym ruchu jest szybkie).

## Konfiguracja

| Zmienna | Domyślnie | Znaczenie |
|---|---|---|
| `TURBO_HANDLE_DIR` | `/dspace/handle-server` | katalog serwera CNRI: `privkey.bin`, `siteinfo.json` (albo `siteinfo.bin`); tylko do odczytu |
| `DSPACE_UI_URL` | `TURBO_PANEL_URL` | `dspace.ui.url` |
| `DSPACE_HANDLE_PREFIX` | `123456789` | `handle.prefix` |
| `DSPACE_HANDLE_ADDITIONAL_PREFIXES` | — | `handle.additional.prefixes`, po przecinku |
| `TURBO_HANDLE_BIND` / `TURBO_HANDLE_PORT` / `TURBO_HANDLE_HTTP_PORT` | `0.0.0.0` / 2641 / 8000 | gdzie słuchać (`--port-http 0` wyłącza HTTP) |

Klucze i rekord site są te same co dla CNRI, więc przejście nie wymaga
zgłoszenia w handle.net. `privkey.bin` musi być bez hasła (tak generuje go
`make-handle-config`). Obsługiwane klucze: RSA (CRT) i DSA.

## Wdrożenie

Zamiast usługi `handle` stosu: ten sam obraz Turbo z poleceniem
`python manage.py serwer_handle`, porty 2641/tcp+udp i 8000/tcp, katalog
`HANDLE_SERVER_DIR` podmontowany tylko do odczytu w `/dspace/handle-server`.
Do zrobienia w fazie 4 (compose).
