-- =============================================================================
-- 02_lakeflow_pipeline/transformations/01_silver.sql  (Lakeflow Spark Declarative Pipeline source)
-- Bronze (raw CSV loads) -> Silver (typed, cleaned, conformed, joined)
-- Pipeline settings: default catalog = testretail, default schema = silver.
-- Tables are written with fully qualified names to testretail.silver.
-- =============================================================================

-- ---------- Dimensions ----------
CREATE OR REFRESH MATERIALIZED VIEW testretail.silver.dim_store
  COMMENT 'Conformed store dimension (25 pilot stores).'
AS SELECT
  CAST(store_id AS STRING)      AS store_id,
  CAST(store_name AS STRING)    AS store_name,
  CAST(region AS STRING)        AS region,
  CAST(city AS STRING)          AS city,
  CAST(state AS STRING)         AS state,
  CAST(store_format AS STRING)  AS store_format,
  CAST(sqft AS INT)             AS sqft,
  CAST(open_date AS DATE)       AS open_date
FROM testretail.bronze.dim_store;

CREATE OR REFRESH MATERIALIZED VIEW testretail.silver.dim_product (
  CONSTRAINT valid_price  EXPECT (regular_price > 0) ON VIOLATION DROP ROW,
  CONSTRAINT cost_below_price EXPECT (unit_cost < regular_price)
)
  COMMENT 'Conformed product dimension with supplier lead time and fill rate.'
AS SELECT
  CAST(p.sku_id AS STRING)          AS sku_id,
  p.sku_name, p.category, p.subcategory, p.brand, p.pack_size,
  CAST(p.regular_price AS DOUBLE)   AS regular_price,
  CAST(p.unit_cost AS DOUBLE)       AS unit_cost,
  CAST(p.case_pack AS INT)          AS case_pack,
  p.supplier_id,
  s.supplier_name,
  CAST(s.lead_time_days AS INT)     AS lead_time_days,
  CAST(s.contract_fill_rate AS DOUBLE) AS contract_fill_rate
FROM testretail.bronze.dim_product p
LEFT JOIN testretail.bronze.dim_supplier s ON p.supplier_id = s.supplier_id;

CREATE OR REFRESH MATERIALIZED VIEW testretail.silver.dim_calendar
  COMMENT 'Daily calendar 2024-11-04 to 2027-01-31 with holidays and partial-quarter flag.'
AS SELECT
  CAST(date AS DATE)          AS date,
  day_of_week,
  CAST(week_start AS DATE)    AS week_start,
  CAST(month AS INT)          AS month,
  CAST(year AS INT)           AS year,
  fiscal_quarter,
  NULLIF(holiday_name, '')    AS holiday_name,
  CAST(is_holiday AS BOOLEAN) AS is_holiday,
  fiscal_quarter IN ('2024-Q4', '2026-Q4') AS is_partial_quarter,
  CAST(date AS DATE) <= DATE '2026-11-15'  AS is_history
FROM testretail.bronze.dim_calendar;

CREATE OR REFRESH MATERIALIZED VIEW testretail.silver.weather (
  CONSTRAINT plausible_temp EXPECT (avg_temp_f BETWEEN -40 AND 130) ON VIOLATION DROP ROW
)
  COMMENT 'Daily regional weather with deviation from seasonal normal.'
AS SELECT
  CAST(date AS DATE) AS date,
  region,
  CAST(avg_temp_f AS DOUBLE)    AS avg_temp_f,
  CAST(normal_temp_f AS DOUBLE) AS normal_temp_f,
  CAST(avg_temp_f AS DOUBLE) - CAST(normal_temp_f AS DOUBLE) AS temp_dev,
  CAST(precip_in AS DOUBLE)     AS precip_in
FROM testretail.bronze.fact_weather;

-- ---------- Promotions expanded to store level ----------
-- region_scope = 'ALL' applies to every store; otherwise to stores in that region.
CREATE OR REFRESH MATERIALIZED VIEW testretail.silver.promo_store (
  CONSTRAINT valid_dates    EXPECT (end_date >= start_date) ON VIOLATION DROP ROW,
  CONSTRAINT valid_discount EXPECT (discount_pct BETWEEN 0 AND 0.6) ON VIOLATION DROP ROW
)
  COMMENT 'One row per promotion x store (region_scope expanded).'
AS SELECT
  p.promo_id,
  p.sku_id,
  s.store_id,
  s.region,
  CAST(p.start_date AS DATE)       AS start_date,
  CAST(p.end_date AS DATE)         AS end_date,
  DATEDIFF(CAST(p.end_date AS DATE), CAST(p.start_date AS DATE)) + 1 AS promo_length,
  p.promo_type,
  CAST(p.discount_pct AS DOUBLE)   AS discount_pct,
  CAST(p.display_flag AS BOOLEAN)  AS display_flag,
  CAST(p.feature_ad_flag AS BOOLEAN) AS feature_ad_flag,
  CAST(p.promo_price AS DOUBLE)    AS promo_price,
  p.status
FROM testretail.bronze.promo_calendar p
JOIN testretail.bronze.dim_store s
  ON p.region_scope = 'ALL' OR p.region_scope = s.region;

-- ---------- Daily store x SKU fact (sales + inventory + legacy forecast) ----------
CREATE OR REFRESH MATERIALIZED VIEW testretail.silver.store_sku_daily (
  CONSTRAINT non_negative_units     EXPECT (units_sold >= 0) ON VIOLATION DROP ROW,
  CONSTRAINT non_negative_inventory EXPECT (on_hand_close >= 0) ON VIOLATION DROP ROW,
  CONSTRAINT price_not_above_regular EXPECT (selling_price <= regular_price + 0.01),
  CONSTRAINT promo_has_id           EXPECT (NOT on_promo OR promo_id IS NOT NULL),
  CONSTRAINT known_store            EXPECT (store_id IS NOT NULL AND sku_id IS NOT NULL) ON VIOLATION FAIL UPDATE
)
  COMMENT 'Daily store x SKU facts: sales, inventory position, stockout flag and root cause, legacy forecast.'
AS SELECT
  CAST(s.date AS DATE)                AS date,
  c.week_start,
  c.fiscal_quarter,
  s.store_id,
  st.region,
  st.store_format,
  s.sku_id,
  p.category,
  p.subcategory,
  CAST(s.units_sold AS INT)           AS units_sold,
  CAST(s.regular_price AS DOUBLE)     AS regular_price,
  CAST(s.selling_price AS DOUBLE)     AS selling_price,
  CAST(s.net_revenue AS DOUBLE)       AS net_revenue,
  CAST(s.net_revenue AS DOUBLE) - CAST(s.units_sold AS INT) * p.unit_cost AS gross_margin,
  CAST(s.on_promo AS BOOLEAN)         AS on_promo,
  NULLIF(s.promo_id, '')              AS promo_id,
  ps.discount_pct,
  ps.display_flag,
  ps.feature_ad_flag,
  CAST(i.on_hand_open AS INT)         AS on_hand_open,
  CAST(i.receipts AS INT)             AS receipts,
  CAST(i.on_hand_close AS INT)        AS on_hand_close,
  CAST(i.on_order AS INT)             AS on_order,
  CAST(i.oos_flag AS BOOLEAN)         AS oos_flag,
  NULLIF(i.oos_root_cause, '')        AS oos_root_cause,
  CAST(f.forecast_units AS DOUBLE)    AS legacy_forecast_units
FROM testretail.bronze.fact_sales_daily s
JOIN testretail.bronze.fact_inventory_daily i
  ON s.date = i.date AND s.store_id = i.store_id AND s.sku_id = i.sku_id
JOIN testretail.bronze.fact_legacy_forecast_daily f
  ON s.date = f.date AND s.store_id = f.store_id AND s.sku_id = f.sku_id
JOIN testretail.silver.dim_store st   ON s.store_id = st.store_id
JOIN testretail.silver.dim_product p  ON s.sku_id = p.sku_id
JOIN testretail.silver.dim_calendar c ON CAST(s.date AS DATE) = c.date
LEFT JOIN testretail.silver.promo_store ps
  ON NULLIF(s.promo_id, '') = ps.promo_id AND s.store_id = ps.store_id;
