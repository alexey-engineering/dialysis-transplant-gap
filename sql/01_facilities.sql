-- One row per dialysis center with a published waitlist percentage (PPPW).
-- CMS publishes it for centers with at least 11 eligible patients under 75.
CREATE VIEW facility AS
SELECT
    ccn,
    state,
    state || '|' || county AS county_id,
    state NOT IN ('AS', 'GU', 'MP', 'PR', 'VI') AS in_states,
    ownership,
    CASE
        WHEN chain IN ('DaVita', 'Fresenius Medical Care', 'Independent') THEN chain
        ELSE 'Other chain'
    END AS chain_group,
    CAST(stars AS INTEGER) AS stars,
    peritoneal = 'Yes' AS peritoneal,
    home_training = 'Yes' AS home_training,
    late_shift = 'Yes' AS late_shift,
    pppw_label AS label,
    pppw_patients AS patients,
    pppw / 100.0 AS share,
    pppw_low / 100.0 AS share_low,
    pppw_high / 100.0 AS share_high,
    swr
FROM raw_facility
WHERE pppw IS NOT NULL;

-- What the source covers, and what it leaves out.
CREATE VIEW coverage AS
SELECT
    COUNT(*) AS centers,
    COUNT(pppw) AS with_pppw,
    COUNT(swr) AS with_swr,
    SUM(stars IS NULL) AS without_stars,
    SUM(stars_code = '281') AS stars_from_prior_year,
    SUM(CASE WHEN pppw IS NOT NULL THEN pppw_patients END) AS patients,
    SUM(pppw_label = 'As Expected') AS as_expected,
    SUM(pppw_label = 'Better than Expected') AS better,
    SUM(pppw_label = 'Worse than Expected') AS worse,
    SUM(pppw_label = 'Worse than Expected' AND pppw = 0) AS worse_at_zero
FROM raw_facility;
