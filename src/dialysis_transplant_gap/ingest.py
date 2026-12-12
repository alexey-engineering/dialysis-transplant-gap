"""Reduce the CMS table to the analysis columns and load it into SQLite."""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import re
import sqlite3
from pathlib import Path

# Allow-list: facility names, addresses and telephone numbers never enter the repository.
COLUMNS = {
    "ccn": "CMS Certification Number (CCN)",
    "state": "State",
    "county": "County/Parish",
    "ownership": "Profit or Non-Profit",
    "chain": "Chain Organization",
    "stars": "Five Star",
    "stars_code": "Five Star Data Availability Code",
    "in_center": "Offers in-center hemodialysis",
    "peritoneal": "Offers peritoneal dialysis",
    "home_training": "Offers home hemodialysis training",
    "late_shift": "Late Shift",
    "pppw_period": "EQRS Date",
    "pppw_label": "PPPW category text",
    "pppw_code": "Patient prevalent transplant waitlist data availability code",
    "pppw_patients": "Number of patients for PPPW",
    "pppw": "Percentage of Prevalent Patients Waitlisted for Kidney Transplant",
    "pppw_low": "95% C.I. (lower limit) for PPPW",
    "pppw_high": "95% C.I. (upper limit) for PPPW",
    "swr_period": "FYSWR Date",
    "swr_label": "FYSWR category text",
    "swr_patients": "Number of patients in this facility for FYSWR",
    "swr": "First Year Standardized Kidney Transplant Waitlist Ratio",
}
NUMERIC = {"stars", "pppw_patients", "pppw", "pppw_low", "pppw_high", "swr_patients", "swr"}
TEXT = re.compile(r"[\w .,&'()/\-]*")
CCN = re.compile(r"[0-9A-Z]{6}")


def clean(name: str, value: str) -> str:
    value = value.strip()
    if name in NUMERIC:
        if value and not 0 <= float(value) < 10_000:  # float() rejects anything that is not a number
            raise ValueError(f"{name} out of range: {value!r}")
    elif not TEXT.fullmatch(value) or len(value) > 60:
        raise ValueError(f"unexpected text in {name}: {value!r}")
    return value


def sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def write_snapshot(raw: Path, snapshot: Path, source: dict) -> None:
    body = raw.read_bytes()
    reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig"), newline=""))
    missing = set(COLUMNS.values()) - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"CMS changed the table; missing columns: {sorted(missing)}")
    rows = sorted([clean(name, row[header]) for name, header in COLUMNS.items()] for row in reader)
    ids = [r[0] for r in rows]
    if len(set(ids)) != len(ids) or not all(CCN.fullmatch(i) for i in ids):
        raise ValueError("facility identifiers are duplicated or malformed")
    text = io.StringIO(newline="")
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows(rows)
    packed = gzip.compress(text.getvalue().encode(), mtime=0)
    snapshot.mkdir(parents=True, exist_ok=True)
    (snapshot / "facilities.csv.gz").write_bytes(packed)
    manifest = {
        "source": source, "source_sha256": sha256(body), "rows": len(rows),
        "snapshot_sha256": sha256(text.getvalue().encode()),
    }
    (snapshot / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def load_snapshot(snapshot: Path, db: Path) -> dict:
    """Verify the snapshot against its manifest and load it. Returns the manifest."""
    manifest = json.loads((snapshot / "manifest.json").read_text())
    body = gzip.decompress((snapshot / "facilities.csv.gz").read_bytes())
    if sha256(body) != manifest["snapshot_sha256"]:
        raise ValueError("snapshot does not match its manifest")
    reader = csv.reader(io.StringIO(body.decode(), newline=""))
    if next(reader) != list(COLUMNS):
        raise ValueError("unexpected snapshot columns")
    rows = [[(float(v) if v else None) if n in NUMERIC else v for n, v in zip(COLUMNS, row, strict=True)]
            for row in reader]
    db.parent.mkdir(parents=True, exist_ok=True)
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE raw_facility (" + ", ".join(
        f"{n} {'REAL' if n in NUMERIC else 'TEXT'}" for n in COLUMNS) + ", PRIMARY KEY (ccn)) STRICT")
    con.executemany(f"INSERT INTO raw_facility VALUES ({','.join('?' * len(COLUMNS))})", rows)  # noqa: S608
    con.commit()
    con.close()
    return manifest
