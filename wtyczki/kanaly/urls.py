from django.urls import path

from wtyczki.kanaly import views

urlpatterns = [
    path("atom", views.kanal, {"format": "atom"}),
    path("rss", views.kanal, {"format": "rss"}),
    path("eksport.<str:format>", views.eksport),
]
