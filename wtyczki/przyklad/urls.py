# Adresy wtyczki: Turbo montuje je pod /__turbo__/przyklad/.
from django.urls import path

from . import views

urlpatterns = [path("", views.strona, name="przyklad")]
