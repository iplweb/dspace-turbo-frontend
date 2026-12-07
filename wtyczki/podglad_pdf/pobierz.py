"""pdf.js (pdfjs-dist z npm, Apache-2.0) do static/podglad_pdf/pdfjs/.

Wersja przypięta, plik sprawdzany sumą sha512 z rejestru npm. Katalog jest
w .gitignore, jak czcionki; robi go `make pdfjs`, deploy/wdroz.sh i obraz
Dockera. Przeglądarka pobiera pdf.js z Turbo, nigdy z CDN.

    uv run python wtyczki/podglad_pdf/pobierz.py
"""

import base64
import hashlib
import io
import shutil
import sys
import tarfile
from pathlib import Path

import httpx

WERSJA = "6.5.438"
SHA512 = "vg8Pw1x+AFKy4AMDvhuWl5cOYV8d698UoEANoFFhc79hqXDnZQqnOXoxw3HG907WHOg1JYOvLhP756boddFxpA=="
ADRES = f"https://registry.npmjs.org/pdfjs-dist/-/pdfjs-dist-{WERSJA}.tgz"
CEL = Path(__file__).resolve().parent / "static" / "podglad_pdf" / "pdfjs"
# Tylko to, czego używa podgląd: biblioteka, worker, czcionki standardowe,
# mapy znaków (CJK), dekodery obrazów (JPEG 2000 i JBIG2 w skanach), profile ICC.
PLIKI = ("build/pdf.min.mjs", "build/pdf.worker.min.mjs", "LICENSE")
KATALOGI = ("standard_fonts/", "cmaps/", "wasm/", "iccs/")


def main():
    dane = (
        httpx.get(ADRES, follow_redirects=True, timeout=120).raise_for_status().content
    )
    suma = base64.b64encode(hashlib.sha512(dane).digest()).decode()
    if suma != SHA512:
        sys.exit(f"pdfjs-dist {WERSJA}: zła suma sha512 ({suma})")
    if CEL.exists():
        shutil.rmtree(CEL)
    with tarfile.open(fileobj=io.BytesIO(dane)) as tar:
        for czlon in tar.getmembers():
            sciezka = czlon.name.removeprefix("package/")
            if not czlon.isfile():
                continue
            if sciezka in PLIKI or sciezka.startswith(KATALOGI):
                cel = (
                    CEL / Path(sciezka).relative_to("build")
                    if sciezka.startswith("build/")
                    else CEL / sciezka
                )
                cel.parent.mkdir(parents=True, exist_ok=True)
                cel.write_bytes(tar.extractfile(czlon).read())
    (CEL / "WERSJA").write_text(WERSJA + "\n")
    print(f"pdf.js {WERSJA} → {CEL}")


if __name__ == "__main__":
    main()
