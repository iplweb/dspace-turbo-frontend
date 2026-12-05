from django.urls import path

from turbo import views

urlpatterns = [
    path("__turbo__/zdrowie", views.zdrowie, name="zdrowie"),
]
