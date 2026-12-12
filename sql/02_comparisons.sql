-- name: histogram
-- Centers by waitlist percentage (5-point bins, open-ended at 50 %) and official label.
SELECT
    MIN(CAST(ROUND(share * 100, 1) / 5 AS INTEGER), 10) * 5 AS bin,
    SUM(label = 'Worse than Expected') AS worse,
    SUM(label = 'As Expected') AS as_expected,
    SUM(label = 'Better than Expected') AS better
FROM facility
GROUP BY bin
ORDER BY bin;

-- name: label_check
-- Centers sharing the "As Expected" label, split into fifths by one indicator (PPPW, 2025)
-- and compared on the other (new patients waitlisted or transplanted, 2022-2024).
WITH ranked AS (
    SELECT share, patients, swr, NTILE(5) OVER (ORDER BY share, ccn) AS fifth
    FROM facility
    WHERE label = 'As Expected' AND swr IS NOT NULL
)
SELECT fifth, COUNT(*) AS centers, MIN(share) AS share_min, MAX(share) AS share_max, AVG(swr) AS swr
FROM ranked
GROUP BY fifth
ORDER BY fifth;

-- name: stars
-- Star rating against access. The rating already includes both waitlist indicators.
WITH national AS (SELECT SUM(share * patients) / SUM(patients) AS share FROM facility)
SELECT
    f.stars,
    COUNT(*) AS centers,
    SUM(f.share * f.patients) / SUM(f.patients) AS share,
    AVG(f.share < n.share / 2) AS below_half,
    SUM(f.share < n.share / 2) AS below_half_centers
FROM facility AS f CROSS JOIN national AS n
WHERE f.stars IS NOT NULL
GROUP BY f.stars
ORDER BY f.stars;

-- name: states
-- States and DC, with the spread between centers inside each one.
WITH placed AS (
    SELECT state, share, patients, PERCENT_RANK() OVER (PARTITION BY state ORDER BY share) AS position
    FROM facility
    WHERE in_states
)
SELECT
    state,
    COUNT(*) AS centers,
    SUM(patients) AS patients,
    SUM(share * patients) / SUM(patients) AS share,
    MIN(CASE WHEN position >= 0.25 THEN share END) AS q1,
    MIN(CASE WHEN position >= 0.75 THEN share END) AS q3
FROM placed
GROUP BY state
HAVING COUNT(*) >= 10
ORDER BY share DESC;

-- name: county_pairs
-- Every pair of centers in the same county: how often is one at least twice the other?
SELECT
    COUNT(*) AS pairs,
    COUNT(DISTINCT a.county_id) AS counties,
    AVG(ABS(a.share - b.share)) AS mean_gap,
    AVG(MAX(a.share, b.share) >= 2 * MIN(a.share, b.share)) AS double_or_more
FROM facility AS a
JOIN facility AS b ON a.county_id = b.county_id AND a.ccn < b.ccn;
