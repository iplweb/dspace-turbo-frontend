from django.test import Client


def test_korzen_301_na_home():
    odp = Client(HTTP_HOST="localhost").get("/")
    assert odp.status_code == 301 and odp["Location"] == "/home"
