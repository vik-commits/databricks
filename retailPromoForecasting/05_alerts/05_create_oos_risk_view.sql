-- =============================================================================
-- 05 · Out-of-stock (OOS) risk for upcoming promotions  +  alert query
-- Run in the SQL editor after step 03 (needs gold.planned_promo_forecast)
-- and step 02 (needs gold.supply_position_latest).
--
-- Creates testretail.gold.v_oos_risk_upcoming, used by:
--   * Dashboard page "Promo Planning & Risk" (dataset ds_upcoming_promos)
--   * Genie space "RetailX Promo Analyst"
--   * The Databricks SQL alert defined at the bottom of this file
--
-- Logic (one row per planned/active promotion x store):
--   forecast_units     promotion-aware model forecast for the promo days (step 03)
--   legacy_plan_units  what today's legacy process would plan (step 03)
--   available_units    on hand + on order on the last history day
--   effective_supply   if the promo starts inside the supplier lead time, nothing more
--                      can arrive in time, so supply = available_units; otherwise we
--                      assume replenishment orders to the legacy plan
--                      (GREATEST(available_units, legacy_plan_units))
--   shortfall_units    forecast demand not covered by effective supply
--   risk_level         High   = coverage < 80%, or any shortfall inside the lead time
--                      Medium = coverage < 97% (the OSA benchmark)
--                      Low    = otherwise
-- =============================================================================

CREATE OR REPLACE VIEW testretail.gold.v_oos_risk_upcoming (
  promo_id           COMMENT 'Promotion identifier.',
  status             COMMENT 'Planned or Active.',
  start_date         COMMENT 'First promo day.',
  end_date           COMMENT 'Last promo day.',
  days_to_start      COMMENT 'Days from the as-of date (last history day) to the promo start. Negative = already running.',
  region             COMMENT 'Store region.',
  store_id           COMMENT 'Store identifier.',
  sku_id             COMMENT 'Promoted SKU.',
  sku_name           COMMENT 'Promoted product name.',
  category           COMMENT 'Product category.',
  promo_type         COMMENT 'TPR, TPR + Endcap, TPR + Circular or BOGO 50%.',
  discount_pct       COMMENT 'Fraction off regular price (0.25 = 25% off).',
  lead_time_days     COMMENT 'Supplier lead time in days.',
  within_lead_time   COMMENT 'True if the promo starts within the supplier lead time (too late to reorder).',
  forecast_units     COMMENT 'Promotion-aware forecast for the promo days, units.',
  legacy_plan_units  COMMENT 'Units the legacy planning process would plan for the promo.',
  available_units    COMMENT 'On hand + on order on the as-of date, units.',
  effective_supply_units COMMENT 'Supply expected to be on shelf for the promo, units.',
  shortfall_units    COMMENT 'Forecast demand not covered by effective supply, units (0 if covered).',
  supply_coverage    COMMENT 'effective_supply_units / forecast_units.',
  revenue_at_risk    COMMENT 'shortfall_units x promo price, USD (before substitution).',
  risk_level         COMMENT 'High, Medium or Low stockout risk.',
  as_of_date         COMMENT 'Last day of actuals the supply position is taken from.'
)
COMMENT 'Stockout risk for planned and active promotions by store: promotion-aware forecast vs. available and planned supply. Use for OOS-risk alerts. risk_level High = coverage below 80% or a shortfall inside the supplier lead time.'
AS
WITH base AS (
  SELECT
    f.promo_id, f.status, f.start_date, f.end_date,
    DATEDIFF(f.start_date, sp.as_of_date)                     AS days_to_start,
    f.region, f.store_id, f.sku_id, f.sku_name, f.category, f.promo_type, f.discount_pct,
    sp.lead_time_days,
    DATEDIFF(f.start_date, sp.as_of_date) <= sp.lead_time_days AS within_lead_time,
    f.forecast_units,
    f.legacy_plan_units,
    sp.available_units,
    f.forecast_revenue / NULLIF(f.forecast_units, 0)          AS promo_price,
    sp.as_of_date
  FROM testretail.gold.planned_promo_forecast f
  JOIN testretail.gold.supply_position_latest sp
    ON f.store_id = sp.store_id AND f.sku_id = sp.sku_id
  WHERE f.status IN ('Planned', 'Active')
    AND f.forecast_units > 0
),
supply AS (
  SELECT *,
    CASE WHEN within_lead_time THEN available_units
         ELSE GREATEST(available_units, COALESCE(legacy_plan_units, 0)) END AS effective_supply_units
  FROM base
)
SELECT
  promo_id, status, start_date, end_date, days_to_start, region, store_id, sku_id, sku_name,
  category, promo_type, discount_pct, lead_time_days, within_lead_time,
  forecast_units, legacy_plan_units, available_units, effective_supply_units,
  GREATEST(forecast_units - effective_supply_units, 0)                     AS shortfall_units,
  effective_supply_units / forecast_units                                  AS supply_coverage,
  GREATEST(forecast_units - effective_supply_units, 0) * COALESCE(promo_price, 0) AS revenue_at_risk,
  CASE
    WHEN effective_supply_units / forecast_units < 0.80 THEN 'High'
    WHEN within_lead_time AND forecast_units > effective_supply_units THEN 'High'
    WHEN effective_supply_units / forecast_units < 0.97 THEN 'Medium'
    ELSE 'Low'
  END                                                                      AS risk_level,
  as_of_date
FROM supply;

-- Sanity check: expect mostly High/Medium (the legacy plan under-covers promos).
SELECT risk_level, COUNT(*) AS promo_store_rows, ROUND(SUM(shortfall_units)) AS shortfall_units,
       ROUND(SUM(revenue_at_risk)) AS revenue_at_risk
FROM testretail.gold.v_oos_risk_upcoming
GROUP BY risk_level
ORDER BY CASE risk_level WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END;


-- =============================================================================
-- ALERT QUERY  (save as a query named "RetailX · High OOS risk, next 14 days",
-- then create a Databricks SQL alert on it; see 05_alerts/README.md)
-- Triggers when any high-risk promo-store starts in the next 14 days.
-- =============================================================================
SELECT
  COUNT(*)                         AS high_risk_promo_stores,
  COUNT(DISTINCT promo_id)         AS high_risk_promos,
  ROUND(SUM(shortfall_units))      AS shortfall_units,
  ROUND(SUM(revenue_at_risk))      AS revenue_at_risk_usd
FROM testretail.gold.v_oos_risk_upcoming
WHERE risk_level = 'High'
  AND days_to_start BETWEEN 0 AND 14;
