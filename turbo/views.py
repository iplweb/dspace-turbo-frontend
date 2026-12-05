from django.db import connection
from django.http import JsonResponse


def zdrowie(request):
    """Sprawdzenie dla healthchecka: baza odpowiada i sesja jest tylko do odczytu."""
    with connection.cursor() as kursor:
        kursor.execute("show transaction_read_only")
        (tylko_odczyt,) = kursor.fetchone()
    return JsonResponse({"baza": "ok", "tylko_odczyt": tylko_odczyt == "on"})
