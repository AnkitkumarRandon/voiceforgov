"""Capture training-centre data from Skill India Digital Hub (SIDH) for offline import.

The SIDH training-centres page is a JavaScript app: the page URL only sets filters
(PageNumber, PageSize, State) and the centre list is loaded from a JSON API in the background.
This script opens the page in a headless browser and saves every JSON response the page
loads, so you don't need to know the API endpoint.

Setup (once):
    pip install playwright
    python -m playwright install chromium

Usage:
    python scripts/fetch_sidh_centres.py --states RAJASTHAN "UTTAR PRADESH" --pages 3
    # raw JSON is saved to app/data/sidh_raw/<STATE>_p<N>_<k>.json

Be polite: keep the default delay, fetch only what you need, and follow the portal's terms
of use. Share one saved file and the importer can be written to map its fields.
"""
import argparse
import json
import re
import time
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import sync_playwright

BASE = "https://www.skillindiadigital.gov.in/training-centres"
OUT = Path(__file__).resolve().parent.parent / "app" / "data" / "sidh_raw"


def looks_like_centres(data) -> bool:
    """Heuristic: a JSON payload containing a list of dicts that mention centre-ish fields."""
    text = json.dumps(data.get("body", data))[:20000].lower()
    return any(k in text for k in ("centre", "center", "tcname", "trainingcentre", "tc_name")) and "[" in text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--states", nargs="+", default=["RAJASTHAN"])
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--page-size", type=int, default=18)
    ap.add_argument("--delay", type=float, default=3.0, help="seconds between page loads")
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        page = browser.new_page()
        for state in args.states:
            for n in range(1, args.pages + 1):
                captured = []

                def on_response(resp):
                    if "json" in (resp.headers.get("content-type") or ""):
                        try:
                            req = resp.request
                            captured.append((resp.url, {"_request": {"method": req.method, "post_data": req.post_data},
                                                        "body": resp.json()}))
                        except Exception:
                            pass

                page.on("response", on_response)
                url = f"{BASE}?PageNumber={n}&PageSize={args.page_size}&State={quote(json.dumps(state))}"
                print(f"-> {state} page {n}: {url}")
                page.goto(url, wait_until="networkidle", timeout=60000)
                page.wait_for_timeout(2000)
                page.remove_listener("response", on_response)

                hits = [(u, d) for u, d in captured if looks_like_centres(d)]
                safe = re.sub(r"\W+", "_", state)
                for k, (u, d) in enumerate(hits or captured):
                    f = OUT / f"{safe}_p{n}_{k}.json"
                    f.write_text(json.dumps({"source_url": u, "data": d}, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"   saved {len(hits or captured)} JSON response(s)"
                      f"{'' if hits else ' (none looked like centres - check the files / try --headed)'}")
                for u, d in hits[:3]:
                    r = d["_request"]
                    print(f"   API: {r['method']} {u}" + (f"  body={r['post_data'][:200]}" if r["post_data"] else ""))
                time.sleep(args.delay)
        browser.close()
    print(f"\nDone. Raw files in {OUT}")


if __name__ == "__main__":
    main()
