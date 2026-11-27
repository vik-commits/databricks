-- =============================================================================
-- 06b · Example SQL queries for the "RetailX Promo Analyst" Genie space
-- Add each query in the Genie space: Configure > Instructions > SQL Queries > Add.
-- Paste the "Question" line as the question and the SQL as the query.
-- Queries 8 and 9 use parameters (:name); Genie labels their answers "Trusted".
-- =============================================================================

-- 1. Question: How did promo on-shelf availability change after January 2026?
SELECT fiscal_quarter,
       ROUND(1 - SUM(CASE WHEN on_promo THEN oos_days END) / SUM(CASE WHEN on_promo THEN store_sku_days END), 3)         AS promo_osa,
       ROUND(1 - SUM(CASE WHEN NOT on_promo THEN oos_days END) / SUM(CASE WHEN NOT on_promo THEN store_sku_days END), 3) AS nonpromo_osa,
       0.97 AS osa_benchmark
FROM testretail.gold.promo_kpis_daily
GROUP BY fiscal_quarter
ORDER BY fiscal_quarter;

-- 2. Question: Why are we stocking out during promotions? (share of promo stockout days by root cause, Q1-Q3 2026)
SELECT oos_root_cause,
       SUM(oos_days) AS oos_days,
       ROUND(SUM(oos_days) / SUM(SUM(oos_days)) OVER (), 3) AS share_of_promo_oos_days
FROM testretail.gold.oos_root_cause_daily
WHERE on_promo AND fiscal_quarter IN ('2026-Q1', '2026-Q2', '2026-Q3')
GROUP BY oos_root_cause
ORDER BY oos_days DESC;

-- 3. Question: Which categories are hurting most? (last full quarter: revenue attainment and promo OSA)
WITH rev AS (
  SELECT category, SUM(actual_total_revenue) AS actual_revenue, SUM(target_total_revenue) AS target_revenue
  FROM testretail.gold.revenue_vs_target_weekly
  WHERE fiscal_quarter = '2026-Q3'
  GROUP BY category
), osa AS (
  SELECT category, 1 - SUM(oos_days) / SUM(store_sku_days) AS promo_osa
  FROM testretail.gold.promo_kpis_daily
  WHERE on_promo AND fiscal_quarter = '2026-Q3'
  GROUP BY category
)
SELECT r.category,
       ROUND(r.actual_revenue) AS actual_revenue,
       ROUND(r.target_revenue) AS target_revenue,
       ROUND(r.actual_revenue - r.target_revenue) AS gap_to_target,
       ROUND(r.actual_revenue / r.target_revenue, 3) AS attainment,
       ROUND(o.promo_osa, 3) AS promo_osa
FROM rev r JOIN osa o USING (category)
ORDER BY gap_to_target ASC;

-- 4. Question: Which promotions should we fix this week? (high-risk promos starting in the next 7 days)
SELECT promo_id, start_date, sku_name, category, promo_type, discount_pct,
       COUNT(*)                       AS stores_at_risk,
       ROUND(SUM(forecast_units))     AS forecast_units,
       ROUND(SUM(effective_supply_units)) AS supply_units,
       ROUND(SUM(shortfall_units))    AS shortfall_units,
       ROUND(SUM(revenue_at_risk))    AS revenue_at_risk
FROM testretail.gold.v_oos_risk_upcoming
WHERE risk_level = 'High' AND days_to_start BETWEEN 0 AND 7
GROUP BY ALL
ORDER BY revenue_at_risk DESC
LIMIT 15;

-- 5. Question: What was revenue attainment versus target by quarter?
SELECT fiscal_quarter,
       ROUND(SUM(actual_total_revenue)) AS actual_revenue,
       ROUND(SUM(target_total_revenue)) AS target_revenue,
       ROUND(SUM(actual_total_revenue) / SUM(target_total_revenue), 3) AS attainment,
       ROUND(SUM(target_promo_revenue) / SUM(target_total_revenue), 3) AS promo_share_of_target,
       fiscal_quarter IN ('2024-Q4', '2026-Q4') AS is_partial_quarter
FROM testretail.gold.revenue_vs_target_weekly
GROUP BY fiscal_quarter
ORDER BY fiscal_quarter;

-- 6. Question: How much promo revenue could we recover per quarter if promo OSA reached 93%?
SELECT c.fiscal_quarter,
       ROUND(1 - AVG(CASE WHEN f.oos_flag THEN 1 ELSE 0 END), 3) AS promo_osa,
       ROUND(SUM(f.forecast_units * f.price)
             * GREATEST(0.93 - (1 - AVG(CASE WHEN f.oos_flag THEN 1 ELSE 0 END)), 0) * 0.6) AS recoverable_revenue
FROM testretail.gold.promo_aware_forecast f
JOIN testretail.silver.dim_calendar c ON f.date = c.date
WHERE f.is_history AND f.on_promo
GROUP BY c.fiscal_quarter
ORDER BY c.fiscal_quarter;

-- 7. Question: How accurate is the new forecast compared with the legacy forecast?
SELECT segment,
       ROUND(legacy_wmape_instock, 3) AS legacy_wmape,
       ROUND(new_wmape_instock, 3)    AS promotion_aware_wmape,
       ROUND(legacy_bias_instock, 3)  AS legacy_bias,
       ROUND(new_bias_instock, 3)     AS promotion_aware_bias
FROM testretail.gold.forecast_backtest_summary;

-- 8. (Trusted, parameterized) Question: Which regions had the lowest promo OSA in a given quarter?
--    Parameter: quarter (String, default 2026-Q3)
SELECT region,
       ROUND(1 - SUM(oos_days) / SUM(store_sku_days), 3) AS promo_osa,
       SUM(oos_days) AS promo_oos_days
FROM testretail.gold.promo_kpis_daily
WHERE on_promo AND fiscal_quarter = :quarter
GROUP BY region
ORDER BY promo_osa ASC;

-- 9. (Trusted, parameterized) Question: Which SKUs had the worst promo availability in a given quarter?
--    Parameter: quarter (String, default 2026-Q3)
SELECT sku_name, category,
       COUNT(DISTINCT promo_id) AS promos,
       ROUND(SUM(promo_days - oos_days) / SUM(promo_days), 3) AS promo_osa,
       ROUND(SUM(under_forecast_oos_days) / NULLIF(SUM(oos_days), 0), 3) AS under_forecast_share,
       ROUND(SUM(net_revenue)) AS promo_revenue
FROM testretail.gold.promo_performance
WHERE fiscal_quarter = :quarter
GROUP BY sku_name, category
ORDER BY promo_osa ASC
LIMIT 10;
