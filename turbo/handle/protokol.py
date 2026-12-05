"""Protokół Handle System 2.x (RFC 3652, implementacja CNRI Handle.Net 9.3).

Tylko to, czego potrzebuje serwer wyłącznie rozwiązujący handle:
żądania OC_RESOLUTION i OC_GET_SITE_INFO, odpowiedzi z wartościami, błędy,
skrót żądania (RRDG) i podpis odpowiedzi (HS_SIGNED). Układ bajtów odtworzony
z ``net.handle.hdllib.Encoder`` / ``AbstractMessage`` (handle-client 9.3.2)
i sprawdzony bajt w bajt z serwerem CNRI (``tests/test_handle_protokol.py``).

Wszystkie liczby big-endian. „Tablica bajtów” = int4 długość + bajty.
"""

import hashlib
import struct
import time
from dataclasses import dataclass, field

WERSJA = (2, 11)  # Common.MAJOR_VERSION / MINOR_VERSION

KOPERTA = 20  # Common.MESSAGE_ENVELOPE_SIZE
NAGLOWEK = 24  # Common.MESSAGE_HEADER_SIZE
MAKS_UDP = 512  # Common.MAX_UDP_PACKET_SIZE
MAKS_WIADOMOSC = 262144  # Common.MAX_MESSAGE_LENGTH — z zapasem nad tym, co przyjmujemy

ENV_SKOMPRESOWANA = 0x80
ENV_ZASZYFROWANA = 0x40
ENV_OBCIETA = 0x20

# Kody operacji i odpowiedzi (AbstractMessage)
OC_RESOLUTION = 1
OC_GET_SITE_INFO = 2
RC_RESERVED = 0
RC_SUCCESS = 1
RC_ERROR = 2
RC_PROTOCOL_ERROR = 4
RC_OPERATION_NOT_SUPPORTED = 5
RC_HANDLE_NOT_FOUND = 100
RC_VALUES_NOT_FOUND = 200
RC_SERVER_NOT_RESP = 301

# Flagi nagłówka (Encoder.MSG_FLAG_*)
F_AUTH = 0x80000000
F_CERT = 0x40000000
F_ENCR = 0x20000000
F_RECU = 0x10000000
F_CACR = 0x08000000
F_CONT = 0x04000000
F_KPAL = 0x02000000
F_PUBL = 0x01000000
F_RRDG = 0x00800000
F_OVRW = 0x00400000
F_MINT = 0x00200000
F_DNRF = 0x00100000

# AbstractMessage.takeValuesFrom: te flagi odpowiedź przejmuje z żądania.
FLAGI_Z_ZADANIA = F_CERT | F_CACR | F_AUTH | F_ENCR | F_PUBL | F_DNRF | F_RRDG
# Serwer CNRI ustawia je w każdej odpowiedzi (sprawdzone na Handle.Net 9.3.2).
FLAGI_ZAWSZE = F_AUTH | F_RECU
# Wygaśnięcie odpowiedzi: teraz + 12 h (jak serwer CNRI).
WAZNOSC_S = 43200

HASH_SHA256 = 3  # Common.HASH_CODE_SHA256
HASH_SHA1 = 2
HASH_MD5_STARY = 0


class BladProtokolu(Exception):
    pass


# --- prymitywy ------------------------------------------------------------------


def i2(n):
    return struct.pack(">H", n & 0xFFFF)


def i4(n):
    return struct.pack(">I", n & 0xFFFFFFFF)


def tablica(b: bytes | None) -> bytes:
    b = b or b""
    return i4(len(b)) + b


class Czytnik:
    def __init__(self, dane: bytes, poz=0, koniec=None):
        self.d = dane
        self.p = poz
        self.k = len(dane) if koniec is None else koniec

    def _wez(self, n):
        if n < 0 or self.p + n > self.k:
            raise BladProtokolu("wiadomość ucięta")
        w = self.d[self.p : self.p + n]
        self.p += n
        return w

    def int4(self):
        return struct.unpack(">I", self._wez(4))[0]

    def int2(self):
        return struct.unpack(">H", self._wez(2))[0]

    def bajt(self):
        return self._wez(1)[0]

    def tablica(self, maks=65536):
        n = self.int4()
        if n > maks:
            raise BladProtokolu(f"za długie pole ({n} B)")
        return self._wez(n)


# --- koperta i nagłówek ---------------------------------------------------------


@dataclass
class Koperta:
    major: int
    minor: int
    flagi: int  # bity kompresji/szyfrowania/obcięcia
    sugerowany_major: int
    sugerowany_minor: int
    sesja: int
    zadanie: int
    wiadomosc: int
    dlugosc: int

    @classmethod
    def z_bajtow(cls, b: bytes):
        if len(b) < KOPERTA:
            raise BladProtokolu("za krótka koperta")
        major, minor, f, sug_minor, sesja, zad, wiad, dl = struct.unpack(
            ">BBBBIIII", b[:KOPERTA]
        )
        sug_major = f & 0x03
        if sug_major == 0:  # Encoder.decodeEnvelope
            sug_major, sug_minor = major, minor
        if dl > MAKS_WIADOMOSC:
            raise BladProtokolu(f"zła długość wiadomości: {dl}")
        return cls(major, minor, f & 0xE0, sug_major, sug_minor, sesja, zad, wiad, dl)

    def do_bajtow(self) -> bytes:
        return struct.pack(
            ">BBBBIIII",
            self.major,
            self.minor,
            (self.flagi & 0xE0) | (self.sugerowany_major & 0x03),
            self.sugerowany_minor,
            self.sesja,
            self.zadanie,
            self.wiadomosc,
            self.dlugosc,
        )


@dataclass
class Naglowek:
    opcode: int
    kod: int
    flagi: int
    numer_site: int
    rekursja: int
    wygasa: int
    dlugosc_tresci: int

    @classmethod
    def z_bajtow(cls, b: bytes):
        if len(b) < NAGLOWEK:
            raise BladProtokolu("za krótki nagłówek")
        op, kod, flagi, nr, rek, _, wyg, dl = struct.unpack(">IIIHBBII", b[:NAGLOWEK])
        return cls(op, kod, flagi, nr, rek, wyg, dl)

    def do_bajtow(self) -> bytes:
        return struct.pack(
            ">IIIHBBII",
            self.opcode,
            self.kod,
            self.flagi,
            self.numer_site,
            self.rekursja,
            0,
            self.wygasa,
            self.dlugosc_tresci,
        )


def wersja_co_najmniej(wersja, major, minor):
    """AbstractMessage.hasEqualOrGreaterVersion (z wyjątkiem dla wersji 5)."""
    wm, wn = wersja
    if wm == 5:
        return major == 5 and wn >= minor
    if major == 5:
        return True
    return (wm, wn) >= (major, minor)


def wersja_odpowiedzi(koperta: Koperta):
    """AbstractResponse: wersja sugerowana przez klienta, przycięta do naszej."""
    w = (koperta.sugerowany_major, koperta.sugerowany_minor)
    return WERSJA if wersja_co_najmniej(w, *WERSJA) else w


# --- żądania ---------------------------------------------------------------------


@dataclass
class Zadanie:
    koperta: Koperta
    naglowek: Naglowek
    surowe: bytes  # nagłówek + treść (do skrótu RRDG)
    handle: bytes = b""
    indeksy: list[int] = field(default_factory=list)
    typy: list[bytes] = field(default_factory=list)


def dekoduj_zadanie(koperta: Koperta, wiadomosc: bytes) -> Zadanie:
    """Nagłówek + treść (bez podpisu). Tylko żądania, nie odpowiedzi."""
    n = Naglowek.z_bajtow(wiadomosc)
    koniec = NAGLOWEK + n.dlugosc_tresci
    if koniec > len(wiadomosc):
        raise BladProtokolu("treść dłuższa niż wiadomość")
    z = Zadanie(koperta, n, wiadomosc[:koniec])
    if n.kod != RC_RESERVED:
        raise BladProtokolu("to odpowiedź, nie żądanie")
    if n.opcode == OC_RESOLUTION:
        c = Czytnik(wiadomosc, NAGLOWEK, koniec)
        z.handle = c.tablica(maks=4096)
        z.indeksy = [c.int4() for _ in range(_licznik(c, 1024))]
        z.typy = [c.tablica(maks=4096) for _ in range(_licznik(c, 1024))]
    return z


def _licznik(c: Czytnik, maks):
    n = c.int4()
    if n > maks:
        raise BladProtokolu("za długa lista")
    return n


def koduj_zadanie_rozwiazania(
    handle: bytes, *, typy=(), indeksy=(), flagi=0, zadanie_id=1, wersja=WERSJA, sesja=0
) -> bytes:
    """Do testów i pomiarów: gotowa wiadomość z kopertą (jak klient Javy)."""
    tresc = tablica(handle) + i4(len(indeksy)) + b"".join(i4(i) for i in indeksy)
    tresc += i4(len(typy)) + b"".join(tablica(t) for t in typy)
    return _z_koperta(OC_RESOLUTION, flagi, tresc, zadanie_id, wersja, sesja)


def koduj_zadanie_site_info(*, flagi=0, zadanie_id=1, wersja=WERSJA) -> bytes:
    return _z_koperta(OC_GET_SITE_INFO, flagi, b"", zadanie_id, wersja, 0)


def _z_koperta(opcode, flagi, tresc, zadanie_id, wersja, sesja):
    n = Naglowek(opcode, RC_RESERVED, flagi, 0, 0, 0, len(tresc))
    wiad = n.do_bajtow() + tresc + i4(0)  # bez podpisu
    k = Koperta(*wersja, 0, *wersja, sesja, zadanie_id, 0, len(wiad))
    return k.do_bajtow() + wiad


# --- wartości ---------------------------------------------------------------------

PERM_ADMIN_READ, PERM_ADMIN_WRITE, PERM_PUBLIC_READ, PERM_PUBLIC_WRITE = 8, 4, 2, 1


def koduj_wartosc(
    indeks,
    typ: bytes,
    dane: bytes,
    *,
    ttl=100,
    znacznik_czasu=100,
    uprawnienia=PERM_ADMIN_READ | PERM_PUBLIC_READ,
) -> bytes:
    """Encoder.encodeHandleValue; domyślne jak w org.dspace.handle.HandlePlugin."""
    return (
        i4(indeks)
        + i4(znacznik_czasu)
        + bytes([0])  # ttlType: względny
        + i4(ttl)
        + bytes([uprawnienia])
        + tablica(typ)
        + tablica(dane)
        + i4(0)  # brak referencji
    )


def typ_wartosci(zakodowana: bytes) -> bytes:
    return Czytnik(zakodowana, 14).tablica()


def indeks_wartosci(zakodowana: bytes) -> int:
    return struct.unpack(">I", zakodowana[:4])[0]


# --- odpowiedzi -------------------------------------------------------------------


@dataclass
class Odpowiedz:
    opcode: int
    kod: int
    tresc: bytes  # bez skrótu żądania; dokleja go koduj_odpowiedz


def _skrot_zadania(zadanie: Zadanie, wersja) -> bytes:
    """AbstractResponse.takeDigestOfRequest."""
    if not wersja_co_najmniej(wersja, 2, 1):
        return bytes([HASH_MD5_STARY]) + tablica(hashlib.md5(zadanie.surowe).digest())
    if wersja_co_najmniej(wersja, 2, 7):
        return bytes([HASH_SHA256]) + hashlib.sha256(zadanie.surowe).digest()
    return bytes([HASH_SHA1]) + hashlib.sha1(zadanie.surowe).digest()


def odpowiedz_rozwiazania(handle: bytes, wartosci: list[bytes]) -> Odpowiedz:
    tresc = tablica(handle) + i4(len(wartosci)) + b"".join(wartosci)
    return Odpowiedz(OC_RESOLUTION, RC_SUCCESS, tresc)


def odpowiedz_bledu(opcode, kod, komunikat: bytes | None = None) -> Odpowiedz:
    return Odpowiedz(opcode, kod, tablica(komunikat))


def odpowiedz_site_info(rekord: bytes) -> Odpowiedz:
    return Odpowiedz(OC_GET_SITE_INFO, RC_SUCCESS, rekord)


def koduj_odpowiedz(
    zadanie: Zadanie, odp: Odpowiedz, *, numer_site=0, podpisz=None, teraz=None
) -> tuple[Koperta, bytes]:
    """Koperta (bez ustawionej długości) i wiadomość: nagłówek + treść + podpis.

    ``podpisz(bajty) -> (algorytm_skrotu: bytes, podpis: bytes)``, gdy klient
    prosi o certyfikat (flaga CERT).
    """
    kz = zadanie.koperta
    wersja = wersja_odpowiedzi(kz)
    flagi = (zadanie.naglowek.flagi & FLAGI_Z_ZADANIA) | FLAGI_ZAWSZE
    if not wersja_co_najmniej(wersja, 2, 1):
        flagi &= ~F_RRDG
    tresc = odp.tresc
    if flagi & F_RRDG:
        tresc = _skrot_zadania(zadanie, wersja) + tresc
    naglowek = Naglowek(
        odp.opcode,
        odp.kod,
        flagi,
        numer_site,
        zadanie.naglowek.rekursja,
        int(teraz if teraz is not None else time.time()) + WAZNOSC_S,
        len(tresc),
    ).do_bajtow()
    cialo = naglowek + tresc
    koperta = Koperta(*wersja, 0, *WERSJA, kz.sesja, kz.zadanie, 0, 0)
    podpis = b""
    if (flagi & F_CERT) and podpisz is not None:
        podpis = _podpis(cialo, koperta, wersja, podpisz)
    return koperta, cialo + tablica(podpis)


def _podpis(cialo, koperta, wersja, podpisz):
    """AbstractMessage.signMessage(Signature), sesja bez licznika (0)."""
    do_podpisu = b""
    if wersja_co_najmniej(wersja, 2, 6):
        do_podpisu = bytes(wersja)
        if wersja_co_najmniej(wersja, 2, 8):
            do_podpisu += bytes([koperta.sugerowany_major, koperta.sugerowany_minor])
        if wersja_co_najmniej(wersja, 2, 7):
            do_podpisu += i4(koperta.sesja) + i4(koperta.zadanie) + i4(0)
        else:
            # „painful bug” CNRI: offset nadpisywany, więc żywe są tylko
            # pierwsze 4 bajty pól (ostatni zapis: licznik sesji = 0).
            do_podpisu += i4(0) + bytes(8)
    alg, sygnatura = podpisz(do_podpisu + cialo, wersja)
    sekcja = tablica(alg) + tablica(sygnatura)
    return (
        bytes([0, 0])  # wersja, zarezerwowany
        + i2(0)  # flagi
        + tablica(b"")  # podpisujący: pusty handle
        + i4(0)  # licznik sesji
        + tablica(b"HS_SIGNED")
        + i4(len(sekcja))
        + sekcja
    )


def pakiety_udp(koperta: Koperta, wiadomosc: bytes) -> list[bytes]:
    """Dzieli wiadomość na pakiety UDP po 512 B (z kopertą)."""
    kawalek = MAKS_UDP - KOPERTA
    czesci = [wiadomosc[i : i + kawalek] for i in range(0, len(wiadomosc), kawalek)]
    wynik = []
    for nr, c in enumerate(czesci or [b""]):
        k = Koperta(**{**koperta.__dict__, "wiadomosc": nr, "dlugosc": len(wiadomosc)})
        if len(czesci) > 1:
            k.flagi |= ENV_OBCIETA
        wynik.append(k.do_bajtow() + c)
    return wynik


def ramka_tcp(koperta: Koperta, wiadomosc: bytes) -> bytes:
    k = Koperta(**{**koperta.__dict__, "dlugosc": len(wiadomosc)})
    return k.do_bajtow() + wiadomosc
