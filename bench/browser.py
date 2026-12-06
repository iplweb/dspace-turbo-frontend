"""Time-to-content of the same pages in dspace-turbo-frontend and dspace-angular.

For every page and frontend: a fresh browser context (cold browser cache) per
load, the time from navigation start until a given text is visible on the page,
then the requests and bytes transferred until the network is idle. Reports the
median of --runs loads.

    uv run --with playwright python bench/browser.py \
        --turbo http://localhost:8097 --angular http://localhost:8098 \
        --pages bench/pages.json --out bench/results/browser.json

pages.json: [{"label": ..., "path": ..., "text": <visible text that means the
page content is there>}, ...]
"""

import argparse
import json
import statistics
import time
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright


def load(browser, url, text):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    count = [0, 0]

    def finished(request):
        count[0] += 1
        response = request.response()
        if response is not None:
            count[1] += request.sizes()["responseBodySize"]

    page.on("requestfinished", finished)
    t0 = time.perf_counter()
    page.goto(url, wait_until="commit")
    try:
        page.locator(f"text={text} >> visible=true").first.wait_for(timeout=30000)
    except PlaywrightTimeout:
        # counted as a failed load and reported, not as a time
        print(f"  timeout: {url}", flush=True)
        ctx.close()
        return None
    ms = (time.perf_counter() - t0) * 1000
    page.wait_for_load_state("networkidle")
    ctx.close()
    return ms, count[0], count[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--turbo", required=True)
    ap.add_argument("--angular", required=True)
    ap.add_argument("--pages", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", type=int, default=5)
    args = ap.parse_args()
    pages = json.loads(Path(args.pages).read_text())
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for pg in pages:
            for name, base in (("turbo", args.turbo), ("angular", args.angular)):
                # one warm-up load (server-side caches, JIT), not counted
                load(browser, base + pg["path"], pg["text"])
                loads = [
                    load(browser, base + pg["path"], pg["text"])
                    for _ in range(args.runs)
                ]
                runs = [r for r in loads if r is not None]
                if not runs:
                    results.append(
                        {
                            "label": pg["label"],
                            "path": pg["path"],
                            "frontend": name,
                            "failed": len(loads),
                        }
                    )
                    continue
                row = {
                    "label": pg["label"],
                    "path": pg["path"],
                    "frontend": name,
                    "ms": round(statistics.median(r[0] for r in runs)),
                    "ms_all": [round(r[0]) for r in runs],
                    "requests": round(statistics.median(r[1] for r in runs)),
                    "kb": round(statistics.median(r[2] for r in runs) / 1024),
                    "failed": len(loads) - len(runs),
                }
                results.append(row)
                print(
                    f"{row['label']:40} {name:8} {row['ms']:6} ms "
                    f"{row['requests']:4} req {row['kb']:6} KB",
                    flush=True,
                )
        browser.close()
    Path(args.out).write_text(json.dumps(results, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
