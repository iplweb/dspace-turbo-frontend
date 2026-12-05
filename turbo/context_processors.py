from django.conf import settings


def turbo(request):
    return {
        "nazwa_repozytorium": settings.TURBO_NAZWA,
        # Przełącznik języka tylko, gdy jest z czego wybierać.
        "jezyki": settings.LANGUAGES if len(settings.LANGUAGES) > 1 else [],
    }
