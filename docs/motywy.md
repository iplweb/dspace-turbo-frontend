# Motywy: wygląd bez zmiany kodu

Motyw to katalog z dwoma podkatalogami. Wystarczy wskazać go w `.env`:

    TURBO_MOTYW=/sciezka/do/motywu

```
motyw/
  templates/turbo/   szablony, które podmieniasz (tylko te, które chcesz zmienić)
  static/            obrazki, fonty: {% static 'motyw/logo.svg' %}
```

Szablon z motywu ma pierwszeństwo przed szablonem Turbo o tej samej nazwie.
Czego nie ma w motywie, zostaje domyślne. Gotowy przykład: `motywy/przyklad/`
(uruchom z `TURBO_MOTYW=motywy/przyklad`).

## Od najprostszego

1. **Tylko kolory i czcionki: `turbo/motyw.css`.** Dopisywany po bazowym CSS,
   więc wystarczy nadpisać zmienne:

   ```css
   :root{--akcent:#7a1f3d;--akcent-tlo:#f6e9ee}
   @media (prefers-color-scheme:dark){:root{--akcent:#e59ab6}}
   ```

   Zmienne: `--tlo` (tło strony), `--karta` (nagłówek, pola), `--tekst`,
   `--cichy` (tekst drugorzędny), `--linia` (obramowania), `--akcent` (linki,
   przyciski), `--akcent-tlo` (etykiety, filtry).

2. **Nagłówek i stopka: `turbo/_naglowek.html`, `turbo/_stopka.html`.** Logo,
   menu, adres biblioteki. Skopiuj domyślny plik z `turbo/templates/turbo/`
   i zmień.

3. **Dodatki w `<head>`: `turbo/_glowa.html`.** Favicon, font z pliku,
   analityka.

4. **Dowolna strona.** Każdy szablon z `turbo/templates/turbo/` można podmienić
   w całości, np. `rekord.html` (strona rekordu), `_lista_wynikow.html` (jeden
   wynik na liście wyszukiwania i przeglądania), `szukaj.html`, `home.html`.
   Kawałki zaczynające się od `_` są wspólne dla wielu stron, więc zmiana
   działa wszędzie.

## Co warto wiedzieć

- CSS jest wbudowany w stronę (`<style>`), bez osobnego pliku: zero
  dodatkowych żądań. Trzymaj `motyw.css` małym. Duże obrazki dawaj do `static/`.
- Pliki ze `static/` są serwowane od razu, bez `collectstatic` (WhiteNoise).
- Cache stron: klucz zawiera skrót plików szablonów i motywu z chwili startu.
  Po zmianie motywu **zrestartuj Turbo** (np. `kill -HUP` na gunicornie),
  a stare strony z cache przestaną być używane.
- Teksty interfejsu są w szablonach (po polsku), etykiety faset i sortowań
  w `turbo/templatetags/turbo.py`.
- Szablony to zwykły język szablonów Django: `{{ zmienna }}`,
  `{% if %}`, `{% for %}`. Komentarz jednoliniowy `{# … #}` (każda linia
  osobno).
