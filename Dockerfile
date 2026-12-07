FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim AS budowa
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY manage.py ./
COPY turbo_site ./turbo_site
COPY turbo ./turbo
COPY templates ./templates
# Wtyczki wbudowane; włącza je TURBO_WTYCZKI (docs/plugins.md).
COPY wtyczki ./wtyczki
# Skompilowane tłumaczenia (.mo) są w repo: obraz nie potrzebuje gettext.
COPY locale ./locale
# Czcionki z ustawień wyglądu (npm, jak frontend dspace-iplweb): serwowane
# przez Turbo, przeglądarka nie sięga do żadnego CDN.
COPY bin/fonts.py ./bin/fonts.py
RUN uv run --no-sync python bin/fonts.py
# pdf.js dla wtyczki podglad_pdf (z npm, suma sprawdzana).
RUN uv run --no-sync python wtyczki/podglad_pdf/pobierz.py
RUN DSPACE_DB_HOST=/nieistotne uv run --no-sync python manage.py collectstatic --noinput

FROM python:3.14-slim-trixie
WORKDIR /app
# UID spoza kontenera bazy: peer auth na współdzielonym sockecie go odrzuci,
# więc Turbo loguje się wyłącznie rolą dspace_turbo z hasłem.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin turbo
COPY --from=budowa /app /app
# Mniejsze warianty banera i logo (turbo/obrazy.py): jedyny katalog z zapisem.
RUN mkdir -p /app/media-cache && chown turbo /app/media-cache
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 TURBO_STATIC_ROOT=/app/staticroot
USER turbo
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/__turbo__/zdrowie')"
CMD ["gunicorn", "turbo_site.wsgi", "--bind", "0.0.0.0:8000", "--workers", "4", "--access-logfile", "-", "--no-control-socket"]
