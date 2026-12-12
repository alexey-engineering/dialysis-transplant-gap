"""Command line: build the report from the committed snapshot, optionally refreshing it first."""
from __future__ import annotations

import argparse
from pathlib import Path

from . import analysis, dashboard, fetch, ingest

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser(prog="dialysis_transplant_gap", description=__doc__)
    parser.add_argument("--refresh", action="store_true",
                        help="download the current CMS table (about 7 MB) and replace the snapshot")
    parser.add_argument("--output", type=Path, default=ROOT / "reports", help="directory for the report files")
    args = parser.parse_args()

    raw, snapshot, db = ROOT / "data/raw/facilities.csv", ROOT / "data/snapshot", ROOT / "data/interim/centers.db"
    if args.refresh:
        ingest.write_snapshot(raw, snapshot, fetch.download(raw))
    manifest = ingest.load_snapshot(snapshot, db)
    results = analysis.run(db, ROOT / "sql", manifest)
    analysis.write_json(results, args.output / "results.json")
    dashboard.build(results, args.output / "dashboard.xlsx")
    print(f"Wrote {args.output / 'results.json'} and {args.output / 'dashboard.xlsx'}")


if __name__ == "__main__":
    main()
