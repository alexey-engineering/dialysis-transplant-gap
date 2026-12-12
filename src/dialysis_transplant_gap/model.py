"""Separate real differences between centers from sampling noise."""
from __future__ import annotations

import numpy as np
from scipy import optimize, stats
from scipy.special import betaln


def fit_beta(share: np.ndarray, patients: np.ndarray) -> tuple[float, float]:
    """Beta distribution of true center shares, by beta-binomial maximum likelihood.

    Counts may be fractional because CMS publishes age-standardized percentages.
    """
    listed, rest = share * patients, (1 - share) * patients

    def loss(t):
        a, b = np.exp(t)
        return -(betaln(listed + a, rest + b) - betaln(a, b)).mean()

    fit = optimize.minimize(loss, [1.0, 2.5], method="Nelder-Mead", options={"xatol": 1e-5, "fatol": 1e-9})
    if not fit.success:
        raise RuntimeError(f"beta-binomial fit failed: {fit.message}")
    a, b = np.exp(fit.x)
    return float(a), float(b)


def spread(a: float, b: float) -> dict[str, float]:
    low, high = stats.beta.ppf([0.1, 0.9], a, b)
    return {"p10": float(low), "p90": float(high), "ratio": float(high / low)}


def noise(share: np.ndarray, patients: np.ndarray) -> float:
    """Average binomial sampling variance; n - 1 makes it unbiased when estimated from the observed share."""
    return float((share * (1 - share) / (patients - 1)).mean())


def pooled_variance(values: np.ndarray, groups: np.ndarray) -> float:
    """Variance of values around their own group mean."""
    count = np.bincount(groups)
    mean = np.bincount(groups, values) / count
    return float(((values - mean[groups]) ** 2).sum() / (count - 1).sum())


def partition(share: np.ndarray, patients: np.ndarray, county: np.ndarray, state: np.ndarray) -> dict[str, float]:
    """Split the real variance into center, county and state parts (method of moments)."""
    error = noise(share, patients)
    center = pooled_variance(share, county) - error
    within_state = pooled_variance(share, state) - error
    total = float(share.var(ddof=1)) - error
    return {"center": center / total, "county": (within_state - center) / total,
            "state": (total - within_state) / total, "signal": total / (total + error)}


def flagged(share: np.ndarray, patients: np.ndarray, a: float, b: float, national: float) -> np.ndarray:
    """Centers whose 95 % posterior interval excludes the national share."""
    below = stats.beta.cdf(national, a + share * patients, b + (1 - share) * patients)
    return (below > 0.975) | (below < 0.025)
