# Adresy wtyczki: Turbo montuje je pod /__turbo__/logowanie/.
from django.urls import path

from . import views

urlpatterns = [path("panel", views.do_panelu, name="logowanie_panel")]
