"""Przepis klucza dla silnika (/__turbo__/silnik/przepis) nie wychodzi poza serwer.

Silnik pyta gunicorna wprost, bez X-Forwarded-For; każde żądanie przez proxy
(silnik, nginx, Caddy) ma ten nagłówek i dostaje 404. Silnik w Rust sam też
odpowiada 404 na /__turbo__/silnik/* (silnik-rust/src/main.rs, `wewnetrzna`).
"""

import pytest
from django.http import Http404
from django.test import RequestFactory

from turbo import silnik


def test_przez_proxy_404():
    zadanie = RequestFactory().get("/__turbo__/silnik/przepis", HTTP_X_FORWARDED_FOR="203.0.113.7")
    with pytest.raises(Http404):
        silnik.widok_przepisu(zadanie)
