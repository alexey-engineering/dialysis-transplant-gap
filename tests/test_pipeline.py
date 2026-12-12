import csv
import gzip
import json
import sqlite3
from pathlib import Path

import pytest

from dialysis_transplant_gap import analysis, dashboard, fetch, ingest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = {"url": "https://data.cms.gov/x.csv", "modified": "2026-10-22"}


def center(ccn: str, share="", county="A", state="TX", label="As Expected", patients="100", **extra) -> dict:
    base = {name: "" for name in ingest.COLUMNS}
    values = base | {"ccn": ccn, "state": state, "county": county, "ownership": "Profit", "chain": "DaVita",
                     "peritoneal": "Yes", "home_training": "No", "late_shift": "No", "pppw": share,
                     "pppw_label": label if share else "Not Available", "pppw_patients": patients} | extra
    return {ingest.COLUMNS[k]: v for k, v in values.items()} | {
        "Facility Name": "Acme Dialysis", "Address Line 1": "1 Main St", "Telephone Number": "(555) 010-0100"}


def write_raw(path: Path, rows: list[dict]) -> Path:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, rows[0])
        writer.writeheader()
        writer.writerows(rows)
    return path


def open_db(tmp_path: Path, rows: list[dict]) -> sqlite3.Connection:
    ingest.write_snapshot(write_raw(tmp_path / "raw.csv", rows), tmp_path / "snapshot", SOURCE)
    ingest.load_snapshot(tmp_path / "snapshot", tmp_path / "db/centers.db")
    con = sqlite3.connect(tmp_path / "db/centers.db")
    con.row_factory = sqlite3.Row
    con.executescript((ROOT / "sql/01_facilities.sql").read_text())
    return con


@pytest.fixture(scope="module")
def queries() -> dict[str, str]:
    return analysis.named_queries((ROOT / "sql/02_comparisons.sql").read_text())


def test_names_addresses_and_phones_never_reach_the_snapshot(tmp_path):
    open_db(tmp_path, [center("000001", "10")]).close()
    text = gzip.decompress((tmp_path / "snapshot/facilities.csv.gz").read_bytes()).decode()
    assert "000001" in text
    assert not any(secret in text for secret in ("Acme", "Main St", "555"))


def test_unpublished_centers_are_counted_but_not_analyzed(tmp_path):
    con = open_db(tmp_path, [center("000001", "0", label="Worse than Expected"), center("000002", "20"),
                             center("000003")])
    cov = con.execute("SELECT * FROM coverage").fetchone()
    assert (cov["centers"], cov["with_pppw"], cov["worse_at_zero"], cov["patients"]) == (3, 2, 1, 200)
    assert [r["ccn"] for r in con.execute("SELECT ccn FROM facility ORDER BY ccn")] == ["000001", "000002"]


def test_histogram_puts_exact_boundaries_in_the_upper_bin(tmp_path, queries):
    shares = ["4.9", "5", "15", "35", "49.9", "50", "84.1"]
    con = open_db(tmp_path, [center(f"00000{i}", s) for i, s in enumerate(shares)])
    assert {r["bin"]: r["as_expected"] for r in con.execute(queries["histogram"])} == {
        0: 1, 5: 1, 15: 1, 35: 1, 45: 1, 50: 2}


def test_county_pairs_compare_only_inside_the_same_county_and_state(tmp_path, queries):
    con = open_db(tmp_path, [center("000001", "10"), center("000002", "30"), center("000003", "20"),
                             center("000004", "90", county="B"), center("000005", "90", state="OK")])
    row = con.execute(queries["county_pairs"]).fetchone()
    assert (row["pairs"], row["counties"]) == (3, 1)
    assert row["mean_gap"] == pytest.approx(0.4 / 3)
    assert row["double_or_more"] == pytest.approx(2 / 3)  # 10-30 and 10-20


def test_low_access_is_measured_against_the_patient_weighted_average(tmp_path, queries):
    con = open_db(tmp_path, [center("000001", "10", patients="300", stars="5"),
                             center("000002", "50", patients="100", stars="1"),
                             center("000003", "9", patients="11", stars="5")])
    rows = {r["stars"]: dict(r) for r in con.execute(queries["stars"])}
    assert rows[5]["below_half_centers"] == 1  # average is about 19.7 %, so only the 9 % center is under half
    assert rows[1]["share"] == pytest.approx(0.5)


@pytest.mark.parametrize("change", [{"pppw": "=1+1"}, {"pppw": "-3"}, {"county": "<script>"}, {"pppw": "nan"},
                                    {"chain": '=HYPERLINK("x")'}, {"ccn": "12"}])
def test_unexpected_content_stops_the_load(tmp_path, change):
    row = center("000001", "10") | {ingest.COLUMNS[k]: v for k, v in change.items()}
    with pytest.raises(ValueError):
        ingest.write_snapshot(write_raw(tmp_path / "raw.csv", [row]), tmp_path / "s", SOURCE)


def test_duplicates_and_missing_columns_stop_the_load(tmp_path):
    with pytest.raises(ValueError, match="duplicated"):
        ingest.write_snapshot(write_raw(tmp_path / "a.csv", [center("000001", "1")] * 2), tmp_path / "s", SOURCE)
    row = center("000001", "1")
    row.pop("PPPW category text")
    with pytest.raises(ValueError, match="missing columns"):
        ingest.write_snapshot(write_raw(tmp_path / "b.csv", [row]), tmp_path / "s", SOURCE)


def test_tampered_snapshot_is_rejected(tmp_path):
    open_db(tmp_path, [center("000001", "10")]).close()
    path = tmp_path / "snapshot/facilities.csv.gz"
    path.write_bytes(gzip.compress(gzip.decompress(path.read_bytes()).replace(b"000001", b"000009")))
    with pytest.raises(ValueError, match="manifest"):
        ingest.load_snapshot(tmp_path / "snapshot", tmp_path / "db/centers.db")


@pytest.mark.parametrize("url", [
    "http://data.cms.gov/provider-data/sites/default/files/resources/ab_1/DFC_FACILITY.csv",
    "https://data.cms.gov.example.com/provider-data/sites/default/files/resources/ab_1/DFC_FACILITY.csv",
    "https://user@data.cms.gov/provider-data/sites/default/files/resources/ab_1/DFC_FACILITY.csv",
    "https://data.cms.gov/provider-data/sites/default/files/resources/ab_1/../../DFC_FACILITY.csv",
    "https://data.cms.gov/provider-data/sites/default/files/resources/ab_1/setup.pkg",
])
def test_only_the_official_table_can_be_downloaded(url):
    with pytest.raises(ValueError):
        fetch.check_file_url(url)


def test_published_source_url_is_accepted():
    manifest = json.loads((ROOT / "data/snapshot/manifest.json").read_text())
    assert fetch.check_file_url(manifest["source"]["url"])


def close(a, b) -> bool:
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(close(x, y) for x, y in zip(a, b, strict=True))
    return a == pytest.approx(b, abs=2e-3) if isinstance(a, float) else a == b


def test_committed_results_come_from_the_committed_snapshot(tmp_path):
    manifest = ingest.load_snapshot(ROOT / "data/snapshot", tmp_path / "centers.db")
    results = analysis.run(tmp_path / "centers.db", ROOT / "sql", manifest)
    analysis.write_json(results, tmp_path / "results.json")
    fresh = json.loads((tmp_path / "results.json").read_text())
    published = json.loads((ROOT / "reports/results.json").read_text())
    assert [k for k in published if not close(published[k], fresh.get(k))] == []
    dashboard.build(results, tmp_path / "dashboard.xlsx")
