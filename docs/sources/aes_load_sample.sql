WITH hexagons AS (
    SELECT
        feature.attributes.OBJECTID AS object_id,
        feature.attributes.GRID_ID AS grid_id,
        feature.attributes.ic_max AS capacity_mw,
        feature.attributes.phase_count AS phase_count,
        NULLIF(TRIM(feature.attributes.ic_max_constr), '') AS limiting_constraint
    FROM (
        SELECT UNNEST(features) AS feature
        FROM read_json_auto($1)
    )
)
SELECT
    COUNT(*) AS total_rows,
    COUNT(DISTINCT object_id) AS unique_object_ids,
    COUNT(DISTINCT grid_id) AS unique_grid_ids,
    COUNT(capacity_mw) AS populated_rows,
    COUNT(*) FILTER (WHERE capacity_mw IS NULL) AS null_rows,
    COUNT(*) FILTER (WHERE capacity_mw = 0) AS zero_rows,
    COUNT(*) FILTER (WHERE capacity_mw > 0) AS positive_rows,
    COUNT(*) FILTER (WHERE capacity_mw < 0) AS negative_rows,
    COUNT(*) FILTER (
        WHERE capacity_mw = 0 AND phase_count IN (0, 1, 2)
            AND limiting_constraint IS NULL
    ) AS zero_without_analysis,
    COUNT(*) FILTER (
        WHERE capacity_mw = 0 AND phase_count = 3
            AND limiting_constraint IS NOT NULL
    ) AS zero_with_constraint,
    total_rows = null_rows + zero_rows + positive_rows + negative_rows AS counts_reconcile,
    zero_rows - zero_without_analysis - zero_with_constraint AS other_zero_rows
FROM hexagons;
