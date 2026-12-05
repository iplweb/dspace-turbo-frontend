"""Klucze i rekord site z katalogu serwera handle (ten sam co dla CNRI).

Z katalogu (``HANDLE_SERVER_DIR`` stosu, montowany tylko do odczytu) czytamy:
- ``privkey.bin`` — klucz prywatny serwera w formacie Handle (``Util.
  getPrivateKeyFromBytes``), poprzedzony int4 typem szyfrowania; obsługujemy
  tylko niezaszyfrowany (tak generuje go ``make-handle-config``);
- ``siteinfo.json`` (Handle.Net 9) albo ``siteinfo.bin`` (starsze) — rekord
  site, który serwer oddaje na OC_GET_SITE_INFO.
"""

import base64
import ipaddress
import json
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import dsa, padding, rsa

from turbo.handle.protokol import Czytnik, i2, i4, tablica, wersja_co_najmniej

ENCRYPT_NONE = 1  # Common.ENCRYPT_NONE
ENCRYPT_NONE_STARE = 0  # bardzo stare pliki: bez nagłówka szyfrowania


class BladKlucza(Exception):
    pass


def _java_bajty(n: int) -> bytes:
    """BigInteger.toByteArray() dla liczby nieujemnej (z bajtem znaku)."""
    return n.to_bytes(n.bit_length() // 8 + 1, "big")


def _liczba(b: bytes) -> int:
    return int.from_bytes(b, "big")


def wczytaj_klucz_prywatny(dane: bytes):
    c = Czytnik(dane)
    szyfrowanie = c.int4()
    if szyfrowanie not in (ENCRYPT_NONE, ENCRYPT_NONE_STARE):
        raise BladKlucza(
            f"privkey.bin jest zaszyfrowany hasłem (typ {szyfrowanie}): Turbo "
            "potrzebuje klucza bez hasła"
        )
    typ = c.tablica()
    pola = []
    while c.p < c.k:
        pola.append(_liczba(c.tablica()))
    if typ == b"RSA_PRIVCRT_KEY":
        n, e, d, p, q, dp, dq, qi = pola[:8]
        return rsa.RSAPrivateNumbers(
            p, q, d, dp, dq, qi, rsa.RSAPublicNumbers(e, n)
        ).private_key()
    if typ == b"DSA_PRIV_KEY":
        x, p, q, g = pola[:4]
        parametry = dsa.DSAParameterNumbers(p, q, g)
        y = pow(g, x, p)
        return dsa.DSAPrivateNumbers(
            x, dsa.DSAPublicNumbers(y, parametry)
        ).private_key()
    if typ == b"RSA_PRIV_KEY":
        raise BladKlucza("klucz RSA bez CRT nieobsługiwany: wygeneruj go ponownie")
    raise BladKlucza(f"nieznany typ klucza prywatnego: {typ!r}")


def bajty_klucza_publicznego(klucz) -> bytes:
    """Util.getBytesFromPublicKey."""
    if isinstance(klucz, rsa.RSAPublicKey):
        n = klucz.public_numbers()
        return (
            tablica(b"RSA_PUB_KEY")
            + i2(0)
            + tablica(_java_bajty(n.e))
            + tablica(_java_bajty(n.n))
            # CNRI rezerwuje miejsce na 4 pola int4, a zapisuje 3: na końcu
            # zostają 4 zera, a siteinfo/pubkey.bin mają je w sobie.
            + bytes(4)
        )
    if isinstance(klucz, dsa.DSAPublicKey):
        n = klucz.public_numbers()
        pn = n.parameter_numbers
        return (
            tablica(b"DSA_PUB_KEY")
            + i2(0)
            + b"".join(tablica(_java_bajty(v)) for v in (pn.q, pn.p, pn.g, n.y))
        )
    raise BladKlucza(f"nieobsługiwany klucz publiczny: {type(klucz)}")


class Podpisujacy:
    """Podpis HS_SIGNED jak ``Util.getDefaultSigId(alg, message)``."""

    def __init__(self, klucz_prywatny):
        self.klucz = klucz_prywatny

    def __call__(self, dane: bytes, wersja) -> tuple[bytes, bytes]:
        sha256 = wersja_co_najmniej(wersja, 2, 7)
        if isinstance(self.klucz, dsa.DSAPrivateKey) and not wersja_co_najmniej(
            wersja, 2, 11
        ):
            sha256 = False
        alg = hashes.SHA256() if sha256 else hashes.SHA1()
        nazwa = b"SHA-256" if sha256 else b"SHA1"
        if isinstance(self.klucz, rsa.RSAPrivateKey):
            return nazwa, self.klucz.sign(dane, padding.PKCS1v15(), alg)
        return nazwa, self.klucz.sign(dane, alg)


# --- rekord site ---------------------------------------------------------------

PROTOKOLY = {"UDP": 0, "TCP": 1, "HTTP": 2, "HTTPS": 3}


def _b64url(s: str) -> int:
    return _liczba(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)))


def _klucz_z_json(pk) -> bytes:
    if pk is None:
        return b""
    if isinstance(pk, str):  # stary format: hex
        return bytes.fromhex(pk)
    fmt, wartosc = pk.get("format"), pk.get("value")
    if fmt == "key":
        if wartosc["kty"] == "RSA":
            klucz = rsa.RSAPublicNumbers(
                _b64url(wartosc["e"]), _b64url(wartosc["n"])
            ).public_key()
        elif wartosc["kty"] == "DSA":
            pn = dsa.DSAParameterNumbers(
                _b64url(wartosc["p"]), _b64url(wartosc["q"]), _b64url(wartosc["g"])
            )
            klucz = dsa.DSAPublicNumbers(_b64url(wartosc["y"]), pn).public_key()
        else:
            raise BladKlucza(f"nieobsługiwany klucz w siteinfo.json: {wartosc['kty']}")
        return bajty_klucza_publicznego(klucz)
    if fmt == "hex":
        return bytes.fromhex(wartosc)
    if fmt == "base64":
        return base64.b64decode(wartosc)
    raise BladKlucza(f"nieznany format klucza w siteinfo.json: {fmt}")


def _adres16(adres: str) -> bytes:
    ip = ipaddress.ip_address(adres)
    return ip.packed.rjust(16, b"\0")  # GsonUtility.fill16


def rekord_site_z_json(d: dict) -> tuple[bytes, int]:
    """Encoder.encodeSiteInfoRecord z siteinfo.json; zwraca też numer seryjny."""
    major, minor = (int(x) for x in str(d.get("protocolVersion", "2.11")).split("."))
    flagi = (0x80 if d.get("primarySite") else 0) | (
        0x40 if d.get("multiPrimary") else 0
    )
    hash_filter = d.get("hashFilter")
    wynik = (
        i2(d.get("version", 1))
        + bytes([major, minor])
        + i2(d.get("serialNumber", 1))
        + bytes([flagi, int(d.get("hashOption", 2))])
        + tablica(hash_filter.encode() if hash_filter else None)
    )
    atrybuty = d.get("attributes") or []
    wynik += i4(len(atrybuty))
    for a in atrybuty:
        wynik += tablica(a["name"].encode()) + tablica(a["value"].encode())
    serwery = d.get("servers") or []
    wynik += i4(len(serwery))
    for s in serwery:
        interfejsy = s.get("interfaces") or s.get("interfaceList") or []
        wynik += (
            i4(s.get("serverId", 0))
            + _adres16(s["address"])
            + tablica(_klucz_z_json(s.get("publicKey")))
            + i4(len(interfejsy))
        )
        for f in interfejsy:
            typ = (2 if f.get("query") else 0) | (1 if f.get("admin") else 0)
            protokol = f["protocol"]
            protokol = PROTOKOLY[protokol] if isinstance(protokol, str) else protokol
            wynik += bytes([typ, protokol]) + i4(f["port"])
    return wynik, d.get("serialNumber", 1)


@dataclass
class KonfiguracjaSerwera:
    rekord_site: bytes
    numer_site: int
    podpisujacy: Podpisujacy | None


def wczytaj_katalog(katalog: Path) -> KonfiguracjaSerwera:
    katalog = Path(katalog)
    if (katalog / "siteinfo.json").exists():
        rekord, numer = rekord_site_z_json(
            json.loads((katalog / "siteinfo.json").read_text())
        )
    elif (katalog / "siteinfo.bin").exists():
        rekord = (katalog / "siteinfo.bin").read_bytes()
        numer = int.from_bytes(rekord[4:6], "big")
    else:
        raise BladKlucza(f"brak siteinfo.json ani siteinfo.bin w {katalog}")
    klucz = katalog / "privkey.bin"
    podpisujacy = (
        Podpisujacy(wczytaj_klucz_prywatny(klucz.read_bytes()))
        if klucz.exists()
        else None
    )
    return KonfiguracjaSerwera(rekord, numer, podpisujacy)
