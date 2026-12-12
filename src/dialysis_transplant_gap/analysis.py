"""Run the SQL comparisons and the models, and collect every reported number."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import numpy as np
import statsmodels.api as sm

from . import model

REPLICATES = 500
SEED = 20261022
TERMS = ("For-profit", "DaVita", "Fresenius Medical Care", "Other chain", "Home hemodialysis training",
         "Peritoneal dialysis", "Late shift", "Per 50 patients")


def named_queries(text: str) -> dict[str, str]:
    parts = re.split(r"^-- name: (\w+)\n", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def codes(values) -> np.ndarray:
    return np.unique(np.asarray(values), return_inverse=True)[1]


def interval(draws) -> list[float]:
    return [float(x) for x in np.percentile(draws, [2.5, 97.5])]


def fifth_means(share: np.ndarray, swr: np.ndarray) -> list[float]:
    order = np.argsort(share, kind="stable")
    return [float(swr[part].mean()) for part in np.array_split(order, 5)]


def bootstrap(f: dict[str, np.ndarray], counties: np.ndarray) -> dict[str, list]:
    """Resample whole counties, because neighboring centers share hospitals and patients."""
    rng = np.random.default_rng(SEED)
    members = np.split(np.argsort(counties, kind="stable"), np.cumsum(np.bincount(counties))[:-1])
    spreads, parts, fifths = [], [], []
    for _ in range(REPLICATES):
        drawn = [members[i] for i in rng.integers(0, len(members), len(members))]
        rows = np.concatenate(drawn)
        copy = np.repeat(np.arange(len(drawn)), [len(d) for d in drawn])  # a county drawn twice counts as two
        share, patients = f["share"][rows], f["patients"][rows]
        spreads.append(list(model.spread(*model.fit_beta(share, patients)).values()))
        inside = f["in_states"][rows] == 1
        split = model.partition(share[inside], patients[inside], codes(copy[inside]), codes(f["state"][rows][inside]))
        parts.append(list(split.values()))
        same = (f["label"][rows] == "As Expected") & ~np.isnan(f["swr"][rows])
        fifths.append(fifth_means(share[same], f["swr"][rows][same]))
    return {"spread": np.array(spreads), "partition": np.array(parts), "fifths": np.array(fifths)}


def adjusted_odds(f: dict[str, np.ndarray], counties: np.ndarray) -> dict[str, dict]:
    """Logistic model of the waitlisted share with state effects and county-clustered errors."""
    design = [f["ownership"] == "Profit", *(f["chain_group"] == c for c in TERMS[1:4]),
              f["home_training"] == 1, f["peritoneal"] == 1, f["late_shift"] == 1, f["patients"] / 50]
    states = codes(f["state"])
    dummies = np.eye(states.max() + 1)[states][:, 1:]
    x = np.column_stack([np.ones(len(states)), *design, dummies]).astype(float)
    y = np.column_stack([f["share"], 1 - f["share"]]) * f["patients"][:, None]
    fit = sm.GLM(y, x, family=sm.families.Binomial()).fit(cov_type="cluster", cov_kwds={"groups": counties})
    low, high = np.exp(fit.conf_int()).T
    return {t: {"or": float(np.exp(fit.params[i])), "low": float(low[i]), "high": float(high[i])}
            for i, t in enumerate(TERMS, start=1)}


def official_width(f: dict[str, np.ndarray]) -> float:
    """Median width of the CMS interval relative to simple sampling noise, on the logit scale."""
    s, low, high = f["share"], f["share_low"], f["share_high"]
    ok = (low > 0) & (high < 1) & (s > 0)
    logit = lambda v: np.log(v / (1 - v))  # noqa: E731
    official = (logit(high[ok]) - logit(low[ok])) / (2 * 1.959964)
    return float(np.median(official * np.sqrt(f["patients"][ok] * s[ok] * (1 - s[ok]))))


def run(db: Path, sql: Path, manifest: dict) -> dict:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    con.executescript((sql / "01_facilities.sql").read_text())
    rows = {name: [dict(r) for r in con.execute(query)]
            for name, query in named_queries((sql / "02_comparisons.sql").read_text()).items()}
    coverage = dict(con.execute("SELECT * FROM coverage").fetchone())
    periods = dict(con.execute("SELECT MAX(pppw_period) AS pppw, MAX(swr_period) AS swr FROM raw_facility").fetchone())
    table = con.execute("SELECT * FROM facility ORDER BY ccn").fetchall()
    con.close()
    f = {k: np.array([np.nan if r[k] is None else r[k] for r in table]) for k in table[0].keys()}
    counties = codes(f["county_id"])
    share, patients = f["share"], f["patients"]
    national = float((share * patients).sum() / patients.sum())
    expected = f["label"] == "As Expected"

    a, b = model.fit_beta(share, patients)
    inside = f["in_states"] == 1
    split = model.partition(share[inside], patients[inside], codes(counties[inside]), codes(f["state"][inside]))
    draws = bootstrap(f, counties)
    spread = model.spread(a, b)
    sensitivity = []
    for fraction in (1.0, 0.75, 0.5):  # patients followed for part of the year carry less information
        n = patients * fraction
        fit = model.fit_beta(share, n)
        real = model.partition(share[inside], n[inside], codes(counties[inside]), codes(f["state"][inside]))
        sensitivity.append({"information": fraction, **model.spread(*fit), "center": real["center"],
                            "signal": real["signal"],
                            "hidden": int((model.flagged(share, n, *fit, national) & expected).sum())})
    for row, ends in zip(rows["label_check"], draws["fifths"].T, strict=True):
        row["swr_low"], row["swr_high"] = interval(ends)
    high_rated = [r for r in rows["stars"] if r["stars"] >= 4]
    return {
        "release": manifest["source"]["modified"], "periods": periods, "coverage": coverage,
        "national": national, "as_expected_share": coverage["as_expected"] / coverage["with_pppw"],
        "as_expected_range": [float(share[expected].min()), float(share[expected].max())],
        "spread": spread | {f"{k}_ci": interval(draws["spread"][:, i]) for i, k in enumerate(spread)},
        "partition": split | {f"{k}_ci": interval(draws["partition"][:, i]) for i, k in enumerate(split)},
        "official_width": official_width(f), "sensitivity": sensitivity, "odds": adjusted_odds(f, counties),
        "high_rated_low_access": {"centers": sum(r["below_half_centers"] for r in high_rated),
                                  "of": sum(r["centers"] for r in high_rated)},
        "county_pairs": rows.pop("county_pairs")[0], **rows,
    }


def write_json(results: dict, path: Path) -> None:
    def tidy(v):
        if isinstance(v, float):
            return round(v, 6)
        if isinstance(v, dict):
            return {k: tidy(x) for k, x in v.items()}
        return [tidy(x) for x in v] if isinstance(v, list) else v

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tidy(results), indent=2, ensure_ascii=False) + "\n")
