# Pod /__turbo__/cytowania/ (turbo/wtyczki.py). Pliki przed stroną: <str:...>
# złapałby też „<uuid>.bib”.
from django.urls import path

from . import views

urlpatterns = [
    path(
        "<str:identyfikator>.bib",
        views.pobierz,
        {"format": "bib"},
        name="cytowania-bib",
    ),
    path(
        "<str:identyfikator>.ris",
        views.pobierz,
        {"format": "ris"},
        name="cytowania-ris",
    ),
    path("<str:identyfikator>", views.cytowania, name="cytowania"),
]
