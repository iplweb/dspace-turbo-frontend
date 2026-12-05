from django.conf import settings


def turbo(request):
    return {"nazwa_repozytorium": settings.TURBO_NAZWA}
