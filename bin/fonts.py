"""Self-hosted fonts for the appearance settings, like dspace-iplweb's frontend.

Downloads the @fontsource-variable packages listed in turbo/wyglad/presets.json
(exported from the appearance engine's fonts.ts) from the npm registry, keeps
the Latin and Latin Extended subsets and writes, for every font:

    turbo/static/turbo/fonty/<id>.css      @font-face rules
    turbo/static/turbo/fonty/files/*.woff2
    turbo/static/turbo/fonty/LICENSES/<id>.txt   (SIL Open Font License)

The same selection as images/frontend/appearance/build.js in dspace-iplweb.
Visitors' browsers load the fonts from Turbo itself, never from a CDN.
Run by `make fonts` and in the Docker build; without the files Turbo uses the
fallback font stacks.

    uv run python bin/fonts.py [--out DIR]
"""

import argparse
import io
import json
import re
import sys
import tarfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
PRESETS = ROOT / "turbo" / "wyglad" / "presets.json"
OUT = ROOT / "turbo" / "static" / "turbo" / "fonty"
REGISTRY = "https://registry.npmjs.org"

FACE = re.compile(r"@font-face\s*{[^}]*}")
LATIN = re.compile(r"url\(\./files/[^)]*-latin(-ext)?-[^)]*\.woff2\)")


def latin_faces(css):
    return [m.group(0) for m in FACE.finditer(css) if LATIN.search(m.group(0))]


def fetch_package(client, pkg):
    name, version = pkg.rsplit("@", 1)
    short = name.split("/")[-1]
    response = client.get(f"{REGISTRY}/{name}/-/{short}-{version}.tgz")
    response.raise_for_status()
    files = {}
    with tarfile.open(fileobj=io.BytesIO(response.content), mode="r:gz") as tar:
        for member in tar.getmembers():
            if member.isfile():
                files[member.name.removeprefix("package/")] = tar.extractfile(
                    member
                ).read()
    return name, files


def install(font, files, out):
    def faces(path):
        data = files.get(path)
        return latin_faces(data.decode()) if data else []

    found = (faces("wght.css") or faces("index.css")) + faces("wght-italic.css")
    if not found:
        raise SystemExit(f"{font['pkg']}: no Latin @font-face rules found")
    rules = []
    for face in found:
        if f"'{font['family']}'" not in face:
            raise SystemExit(f"{font['pkg']}: expected font-family '{font['family']}'")

        def copy(match):
            name = match.group(1)
            (out / "files" / name).write_bytes(files[f"files/{name}"])
            return f"url(files/{name})"

        rules.append(re.sub(r"url\(\./files/([^)]+)\)", copy, face))
    header = (
        f"/* {font['label']}: {font['pkg']}, SIL Open Font License "
        f"(LICENSES/{font['id']}.txt) */\n"
    )
    (out / f"{font['id']}.css").write_text(header + "\n".join(rules) + "\n")
    if "LICENSE" in files:
        (out / "LICENSES" / f"{font['id']}.txt").write_bytes(files["LICENSE"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    fonts = [f for f in json.loads(PRESETS.read_text())["fonts"] if f["pkg"]]
    (args.out / "files").mkdir(parents=True, exist_ok=True)
    (args.out / "LICENSES").mkdir(exist_ok=True)
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        for font in fonts:
            _, files = fetch_package(client, font["pkg"])
            install(font, files, args.out)
            print(f"{font['id']}: ok")
    print(f"{len(fonts)} fonts in {args.out}")


if __name__ == "__main__":
    sys.exit(main())
