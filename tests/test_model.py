import numpy as np
import pytest

from dialysis_transplant_gap import analysis, model


def simulate(rng: np.random.Generator):
    """4,000 centers in 800 counties and 40 states, with known variance at each level."""
    county = np.repeat(np.arange(800), 5)
    state = county // 20
    truth = (0.25 + rng.normal(0, 0.03, 40)[state] + rng.normal(0, 0.02, 800)[county]
             + rng.normal(0, 0.04, 4000)).clip(0.01, 0.99)
    patients = rng.integers(20, 150, 4000)
    return rng.binomial(patients, truth) / patients, patients.astype(float), county, state


def test_partition_recovers_the_simulated_levels_on_average():
    rng = np.random.default_rng(7)
    parts = [model.partition(*simulate(rng)) for _ in range(100)]  # one draw of 40 states is too noisy
    total = 0.03**2 + 0.02**2 + 0.04**2
    for level, sd in (("center", 0.04), ("county", 0.02), ("state", 0.03)):
        assert np.mean([p[level] for p in parts]) == pytest.approx(sd**2 / total, abs=0.03)


def test_beta_fit_recovers_the_true_spread_and_not_the_observed_one():
    rng = np.random.default_rng(3)
    patients = rng.integers(11, 120, 6000).astype(float)
    share = rng.binomial(patients.astype(int), rng.beta(3, 15, 6000)) / patients
    a, b = model.fit_beta(share, patients)
    assert (a, b) == (pytest.approx(3, rel=0.1), pytest.approx(15, rel=0.1))
    spread = model.spread(a, b)
    assert spread["p90"] - spread["p10"] < np.percentile(share, 90) - np.percentile(share, 10)


def test_identical_centers_show_almost_no_signal():
    rng = np.random.default_rng(5)
    patients = np.full(5000, 60.0)
    share = rng.binomial(60, 0.17, 5000) / patients
    groups = np.repeat(np.arange(1000), 5)
    assert abs(model.partition(share, patients, groups, groups // 50)["signal"]) < 0.05


def test_flag_needs_both_distance_and_patients():
    share, patients = np.array([0.05, 0.05, 0.17]), np.array([12.0, 300.0, 300.0])
    assert model.flagged(share, patients, 3.4, 16.9, 0.17).tolist() == [False, True, False]


def test_adjusted_odds_recover_a_known_effect():
    rng = np.random.default_rng(11)
    n = 4000
    home = rng.integers(0, 2, n)
    f = {"ownership": rng.choice(["Profit", "Non-profit"], n), "chain_group": rng.choice(
            ["Independent", *analysis.TERMS[1:4]], n), "home_training": home, "peritoneal": rng.integers(0, 2, n),
         "late_shift": rng.integers(0, 2, n), "patients": rng.integers(30, 150, n).astype(float),
         "state": rng.choice(["A", "B", "C"], n)}
    odds = 0.2 * np.where(home == 1, 1.5, 1.0)
    f["share"] = rng.binomial(f["patients"].astype(int), odds / (1 + odds)) / f["patients"]
    fit = analysis.adjusted_odds(f, np.arange(n) // 4)
    assert fit["Home hemodialysis training"]["or"] == pytest.approx(1.5, rel=0.05)
    assert fit["Late shift"]["low"] < 1 < fit["Late shift"]["high"]
