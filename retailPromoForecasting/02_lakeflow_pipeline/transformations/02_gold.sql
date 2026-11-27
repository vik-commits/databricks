-- =============================================================================
-- 02_lakeflow_pipeline/transformations/02_gold.sql  (Lakeflow Spark Declarative Pipeline source)
-- Silver -> Gold: business-ready tables for the dashboard, Genie, alerts,
-- the forecasting model and the what-if app. Written to testretail.gold.
-- =============================================================================

-- ---------- 1. Daily promo KPIs (dashboard + Genie) ----------
CREATE OR REFRESH MATERIALIZED VIEW testretail.gold.promo_kpis_daily (
  date               COMMENT 'Calendar date.',
  week_start         COMMENT 'Monday that starts the week.',
  fiscal_quarter     COMMENT 'Quarter label such as 2026-Q3. 2024-Q4 and 2026-Q4 are partial quarters.',
  region             COMMENT 'Store region.',
  category           COMMENT 'Product category.',
  on_promo           COMMENT 'True for promoted store-SKU-days.',
  store_sku_days     COMMENT 'Number of store x SKU days in the group.',
  oos_days           COMMENT 'Store x SKU days with a stockout (unmet demand).',
  units_sold         COMMENT 'Units sold.',
  net_revenue        COMMENT 'Revenue after discounts, USD.',
  gross_margin       COMMENT 'Net revenue minus cost of goods, USD.',
  legacy_forecast_units COMMENT 'Sum of the legacy forecast, units.'
)
  COMMENT 'Daily KPIs by region, category and promo flag. On-shelf availability (OSA) = 1 - SUM(oos_days) / SUM(store_sku_days). Aggregate to week or quarter in queries.'
AS SELECT
  date, week_start, fiscal_quarter, region, category, on_promo,
  COUNT(*)                                   AS store_sku_days,
  SUM(CASE WHEN oos_flag THEN 1 ELSE 0 END)  AS oos_days,
  SUM(units_sold)                            AS units_sold,
  SUM(net_revenue)                           AS net_revenue,
  SUM(gross_margin)                          AS gross_margin,
  SUM(legacy_forecast_units)                 AS legacy_forecast_units
FROM testretail.silver.store_sku_daily
GROUP BY ALL;

-- ---------- 2. Revenue vs target (dashboard + Genie) ----------
CREATE OR REFRESH MATERIALIZED VIEW testretail.gold.revenue_vs_target_weekly (
  week_start               COMMENT 'Monday that starts the week.',
  fiscal_quarter           COMMENT 'Quarter of the week start date.',
  category                 COMMENT 'Product category.',
  actual_promo_revenue     COMMENT 'Actual revenue from promoted store-SKU-days, USD.',
  actual_nonpromo_revenue  COMMENT 'Actual revenue from non-promoted store-SKU-days, USD.',
  actual_total_revenue     COMMENT 'Actual total revenue, USD.',
  target_promo_revenue     COMMENT 'Planned promo revenue, USD.',
  target_nonpromo_revenue  COMMENT 'Planned non-promo revenue, USD.',
  target_total_revenue     COMMENT 'Planned total revenue, USD.',
  attainment               COMMENT 'actual_total_revenue / target_total_revenue for the week. For a period, divide summed actuals by summed targets.'
)
  COMMENT 'Weekly actual vs target revenue by category, promo and non-promo.'
AS WITH actual AS (
  SELECT week_start, category,
         SUM(CASE WHEN on_promo THEN net_revenue ELSE 0 END)     AS actual_promo_revenue,
         SUM(CASE WHEN NOT on_promo THEN net_revenue ELSE 0 END) AS actual_nonpromo_revenue,
         SUM(net_revenue)                                        AS actual_total_revenue
  FROM testretail.silver.store_sku_daily
  GROUP BY ALL
)
SELECT
  CAST(t.week_start AS DATE) AS week_start,
  c.fiscal_quarter,
  t.category,
  a.actual_promo_revenue, a.actual_nonpromo_revenue, a.actual_total_revenue,
  CAST(t.target_promo_revenue AS DOUBLE)    AS target_promo_revenue,
  CAST(t.target_nonpromo_revenue AS DOUBLE) AS target_nonpromo_revenue,
  CAST(t.target_total_revenue AS DOUBLE)    AS target_total_revenue,
  a.actual_total_revenue / CAST(t.target_total_revenue AS DOUBLE) AS attainment
FROM testretail.bronze.revenue_targets_weekly t
JOIN testretail.silver.dim_calendar c ON CAST(t.week_start AS DATE) = c.date
LEFT JOIN actual a ON CAST(t.week_start AS DATE) = a.week_start AND t.category = a.category;

-- ---------- 3. Stockout root causes (dashboard + Genie) ----------
CREATE OR REFRESH MATERIALIZED VIEW testretail.gold.oos_root_cause_daily (
  date            COMMENT 'Calendar date.',
  week_start      COMMENT 'Monday that starts the week.',
  fiscal_quarter  COMMENT 'Quarter label.',
  region          COMMENT 'Store region.',
  category        COMMENT 'Product category.',
  on_promo        COMMENT 'True for promoted store-SKU-days.',
  oos_root_cause  COMMENT 'under_forecast, supplier_shortfall or store_execution.',
  oos_days        COMMENT 'Store x SKU stockout days with this cause.'
)
  COMMENT 'Stockout days by root cause. Share of a cause = its oos_days / all oos_days in the same filter.'
AS SELECT date, week_start, fiscal_quarter, region, category, on_promo, oos_root_cause, COUNT(*) AS oos_days
FROM testretail.silver.store_sku_daily
WHERE oos_flag
GROUP BY ALL;

-- ---------- 4. Promotion performance per store (dashboard + Genie) ----------
CREATE OR REFRESH MATERIALIZED VIEW testretail.gold.promo_performance (
  promo_id              COMMENT 'Promotion identifier.',
  store_id              COMMENT 'Store identifier.',
  region                COMMENT 'Store region.',
  sku_id                COMMENT 'Promoted SKU.',
  sku_name              COMMENT 'Promoted product name.',
  category              COMMENT 'Product category.',
  subcategory           COMMENT 'Product subcategory.',
  promo_type            COMMENT 'TPR, TPR + Endcap, TPR + Circular or BOGO 50%.',
  discount_pct          COMMENT 'Fraction off regular price (0.25 = 25% off).',
  display_flag          COMMENT 'Endcap display used.',
  feature_ad_flag       COMMENT 'Featured in circular / digital ad.',
  start_date            COMMENT 'First promo day.',
  end_date              COMMENT 'Last promo day.',
  fiscal_quarter        COMMENT 'Quarter of the promo start date.',
  promo_days            COMMENT 'Promo days observed in history.',
  oos_days              COMMENT 'Promo days with a stockout.',
  osa                   COMMENT 'On-shelf availability during the promo = 1 - oos_days / promo_days.',
  under_forecast_oos_days COMMENT 'Stockout days caused by under-forecasting.',
  units_sold            COMMENT 'Units sold during the promo.',
  net_revenue           COMMENT 'Revenue during the promo, USD.',
  gross_margin          COMMENT 'Margin during the promo, USD.',
  legacy_forecast_units COMMENT 'Legacy forecast for the promo, units.'
)
  COMMENT 'One row per completed or active promotion x store with availability and revenue outcomes.'
AS SELECT
  d.promo_id, d.store_id, d.region, d.sku_id, p.sku_name, d.category, d.subcategory,
  ps.promo_type, ps.discount_pct, ps.display_flag, ps.feature_ad_flag, ps.start_date, ps.end_date,
  c.fiscal_quarter,
  COUNT(*)                                                         AS promo_days,
  SUM(CASE WHEN d.oos_flag THEN 1 ELSE 0 END)                      AS oos_days,
  1 - SUM(CASE WHEN d.oos_flag THEN 1 ELSE 0 END) / COUNT(*)       AS osa,
  SUM(CASE WHEN d.oos_root_cause = 'under_forecast' THEN 1 ELSE 0 END) AS under_forecast_oos_days,
  SUM(d.units_sold)            AS units_sold,
  SUM(d.net_revenue)           AS net_revenue,
  SUM(d.gross_margin)          AS gross_margin,
  SUM(d.legacy_forecast_units) AS legacy_forecast_units
FROM testretail.silver.store_sku_daily d
JOIN testretail.silver.promo_store ps ON d.promo_id = ps.promo_id AND d.store_id = ps.store_id
JOIN testretail.silver.dim_product p  ON d.sku_id = p.sku_id
LEFT JOIN testretail.silver.dim_calendar c ON ps.start_date = c.date
WHERE d.on_promo
GROUP BY ALL;

-- ---------- 5. Latest supply position (alerts + what-if app) ----------
CREATE OR REFRESH MATERIALIZED VIEW testretail.gold.supply_position_latest
  COMMENT 'Inventory position per store x SKU on the last history day: on hand + on order, with supplier lead time.'
AS SELECT
  d.date AS as_of_date, d.store_id, d.region, d.sku_id, d.category,
  d.on_hand_close, d.on_order, d.on_hand_close + d.on_order AS available_units,
  p.lead_time_days, p.case_pack
FROM testretail.silver.store_sku_daily d
JOIN testretail.silver.dim_product p ON d.sku_id = p.sku_id
WHERE d.date = (SELECT MAX(date) FROM testretail.silver.store_sku_daily);

-- ---------- 6. Forecast features: history + planning horizon (model training/scoring) ----------
-- One row per store x SKU x day from 2024-11-04 to 2027-01-31. Future rows have NULL actuals.
CREATE OR REFRESH MATERIALIZED VIEW testretail.gold.forecast_features
  COMMENT 'Model-ready features per store x SKU x day, history and planning horizon. units_sold is censored when oos_flag = true.'
AS WITH grid AS (
  SELECT c.date, c.week_start, c.fiscal_quarter, c.month, c.is_holiday, c.holiday_name, c.is_history,
         s.store_id, s.region, s.store_format,
         p.sku_id, p.category, p.subcategory, p.regular_price
  FROM testretail.silver.dim_calendar c
  CROSS JOIN testretail.silver.dim_store s
  CROSS JOIN testretail.silver.dim_product p
),
promo AS (
  SELECT g.*,
         ps.promo_id, ps.discount_pct, ps.display_flag, ps.feature_ad_flag,
         DATEDIFF(g.date, ps.start_date) + 1 AS promo_day_idx,
         ps.promo_length,
         ps.promo_id IS NOT NULL AS on_promo
  FROM grid g
  LEFT JOIN testretail.silver.promo_store ps
    ON g.store_id = ps.store_id AND g.sku_id = ps.sku_id AND g.date BETWEEN ps.start_date AND ps.end_date
),
promo_ctx AS (
  SELECT *,
    MAX(CASE WHEN on_promo THEN date END) OVER (
      PARTITION BY store_id, sku_id ORDER BY date ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS last_promo_day,
    SUM(CASE WHEN on_promo THEN 1 ELSE 0 END) OVER (PARTITION BY store_id, subcategory, date)
      - CASE WHEN on_promo THEN 1 ELSE 0 END AS n_subcat_promos
  FROM promo
)
SELECT
  x.date, x.week_start, x.fiscal_quarter, x.is_history,
  x.store_id, x.region, x.store_format, x.sku_id, x.category, x.subcategory, x.regular_price,
  DAYOFWEEK(x.date)  AS dow,            -- 1 = Sunday ... 7 = Saturday
  x.month,
  WEEKOFYEAR(x.date) AS week_of_year,
  x.is_holiday, x.holiday_name,
  w.temp_dev, w.precip_in,
  x.on_promo, x.promo_id, x.discount_pct, x.display_flag, x.feature_ad_flag,
  x.promo_day_idx, x.promo_length,
  CASE WHEN x.on_promo THEN NULL ELSE DATEDIFF(x.date, x.last_promo_day) END AS days_since_promo_end,
  x.n_subcat_promos,
  d.units_sold, d.net_revenue, d.selling_price, d.oos_flag, d.legacy_forecast_units
FROM promo_ctx x
LEFT JOIN testretail.silver.weather w ON x.date = w.date AND x.region = w.region
LEFT JOIN testretail.silver.store_sku_daily d
  ON x.date = d.date AND x.store_id = d.store_id AND x.sku_id = d.sku_id;
