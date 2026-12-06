Drop plugin directories here (each a Python package with `__init__.py`,
see docs/plugins.md). They are mounted read-only as /wtyczki and all of them
are switched on by `TURBO_WTYCZKI=...,/wtyczki` in turbo.env. Restart after a
change: `docker compose restart turbo`.
