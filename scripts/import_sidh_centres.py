"""Import real training centres from Skill India Digital Hub into app/data/centres_sidh.json.

Two ways:
  # 1) Call the SIDH API directly (fast, no browser):
  python scripts/import_sidh_centres.py --fetch --states RAJASTHAN "UTTAR PRADESH" --max-pages 5

  # 2) Use files already captured by scripts/fetch_sidh_centres.py (offline):
  python scripts/import_sidh_centres.py --from-raw

Imported states replace the sample centres for those states; other states keep sample data.
Be polite to the portal: keep the delay, fetch only the states you need, credit the source.
"""
import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import sidh  # noqa: E402

OUT = ROOT / "app" / "data" / "centres_sidh.json"
RAW = ROOT / "app" / "data" / "sidh_raw"


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--fetch", action="store_true", help="call the SIDH API")
    g.add_argument("--from-raw", action="store_true", help=f"parse files in {RAW}")
    ap.add_argument("--states", nargs="+", default=["RAJASTHAN"])
    ap.add_argument("--page-size", type=int, default=50)
    ap.add_argument("--max-pages", type=int, default=5, help="0 = all pages")
    ap.add_argument("--delay", type=float, default=2.0)
    ap.add_argument("--replace", action="store_true", help="drop previously imported centres instead of merging")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if args.fetch:
        records = []
        for st in args.states:
            try:
                records += sidh.fetch_state(st, args.page_size, args.max_pages or 1000, args.delay)
            except Exception as e:  # keep going with other states
                print(f"!! {st}: {e}")
    else:
        records = sidh.load_raw_dir(RAW)

    new = sidh.build(records)
    existing = [] if args.replace or not OUT.exists() else json.loads(OUT.read_text(encoding="utf-8"))["centres"]
    merged = {c["id"]: c for c in existing}
    merged.update({c["id"]: c for c in new})
    centres = sorted(merged.values(), key=lambda c: (c["state"], c["district"], c["name"]))
    OUT.write_text(json.dumps({"_meta": {"source": sidh.SOURCE, "url": "https://www.skillindiadigital.gov.in/training-centres"},
                               "centres": centres}, ensure_ascii=False, indent=1), encoding="utf-8")

    by_state: dict[str, list] = {}
    for c in centres:
        by_state.setdefault(c["state"], []).append(c)
    print(f"\nParsed {len(records)} raw records -> {len(new)} centres in known states. File now holds {len(centres)}.")
    for st, cs in by_state.items():
        mapped = sum(1 for c in cs if c["courses"])
        print(f"  {st}: {len(cs)} centres ({mapped} offer courses the app recommends)")
    unmapped = sorted({t for c in new for t in c["trades"] if not sidh.map_trade(t)})
    if unmapped:
        print(f"\nTrades not linked to any app course ({len(unmapped)}):")
        for t in unmapped:
            print(f"  - {t}")
    print(f"\nSaved {OUT.relative_to(ROOT)}. Restart the server to use it.")


if __name__ == "__main__":
    main()
