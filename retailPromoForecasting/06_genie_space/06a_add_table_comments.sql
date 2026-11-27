-- =============================================================================
-- 06a · Unity Catalog metadata for the Genie space
-- Genie reads table and column comments to write correct SQL. The pipeline
-- (step 02) already comments the gold materialized views; this script adds
-- column comments to the tables written by the forecast notebook (step 03).
--
-- Run in the SQL editor AFTER step 03. Re-run it whenever you re-run step 03,
-- because that notebook overwrites these tables (and their column comments).
-- =============================================================================

-- ---------- gold.promo_aware_forecast ----------
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN date             COMMENT 'Calendar date.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN store_id         COMMENT 'Store identifier.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN region           COMMENT 'Store region.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN sku_id           COMMENT 'Product (SKU) identifier.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN category         COMMENT 'Product category: Beverages, Snacks or Household.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN on_promo         COMMENT 'True if the store-SKU-day is on promotion.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN promo_id         COMMENT 'Promotion identifier when on promotion.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN forecast_units   COMMENT 'Promotion-aware model forecast of demand, units.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN units_sold       COMMENT 'Actual units sold (NULL for future dates). Censored on stockout days.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN oos_flag         COMMENT 'True if the shelf ran out that day (history only).';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN legacy_forecast_units COMMENT 'Legacy forecast (legacy_ewma_v3), units.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN regular_price    COMMENT 'Regular shelf price, USD.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN discount_pct     COMMENT 'Promo discount as a fraction (0.25 = 25% off).';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN is_history       COMMENT 'True up to 2026-11-15 (actuals); false for the planning horizon.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN model_version    COMMENT 'Unity Catalog model version that produced the forecast.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN price            COMMENT 'Selling price used for revenue: actual in history, regular x (1 - discount) in the future, USD.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN lost_units_est   COMMENT 'Estimated unmet demand on stockout days = forecast - sold, units.';
ALTER TABLE testretail.gold.promo_aware_forecast ALTER COLUMN lost_revenue_est COMMENT 'Estimated lost revenue on stockout days, USD, before substitution. Multiply by 0.6 for net of 40% substitution.';

-- ---------- gold.planned_promo_forecast ----------
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN promo_id          COMMENT 'Promotion identifier.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN store_id          COMMENT 'Store identifier.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN region            COMMENT 'Store region.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN sku_id            COMMENT 'Promoted SKU.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN sku_name          COMMENT 'Promoted product name.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN category          COMMENT 'Product category.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN promo_type        COMMENT 'TPR, TPR + Endcap, TPR + Circular or BOGO 50%.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN discount_pct      COMMENT 'Fraction off regular price (0.25 = 25% off).';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN display_flag      COMMENT 'Endcap display planned.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN feature_ad_flag   COMMENT 'Featured in circular / digital ad.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN start_date        COMMENT 'First promo day.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN end_date          COMMENT 'Last promo day.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN status            COMMENT 'Planned (future) or Active (running on the as-of date).';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN forecast_days     COMMENT 'Promo days in the planning horizon that were forecast.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN forecast_units    COMMENT 'Promotion-aware forecast for the promo days, units.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN legacy_plan_units COMMENT 'Legacy-style plan: store-SKU average legacy promo forecast (last 90 days) x forecast_days, units.';
ALTER TABLE testretail.gold.planned_promo_forecast ALTER COLUMN forecast_revenue  COMMENT 'forecast_units x promo price, USD.';

-- ---------- gold.forecast_backtest_weekly ----------
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN week_start            COMMENT 'Monday that starts the week (Q1-Q3 2026 backtest).';
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN store_id              COMMENT 'Store identifier.';
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN region                COMMENT 'Store region.';
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN sku_id                COMMENT 'Product (SKU) identifier.';
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN category              COMMENT 'Product category.';
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN promo_week            COMMENT 'True if the SKU was on promotion in the store at any point that week.';
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN oos_days              COMMENT 'Stockout days in the week. Compare forecasts on weeks with oos_days = 0 (in-stock).';
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN units_sold            COMMENT 'Actual units sold in the week.';
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN legacy_forecast_units COMMENT 'Legacy forecast for the week, units.';
ALTER TABLE testretail.gold.forecast_backtest_weekly ALTER COLUMN new_forecast_units    COMMENT 'Promotion-aware forecast for the week (model trained to 2025-12-31), units.';

-- ---------- gold.forecast_backtest_summary ----------
COMMENT ON TABLE testretail.gold.forecast_backtest_summary IS
  'Backtest Q1-Q3 2026 accuracy summary, legacy vs promotion-aware forecast, for promo weeks and non-promo weeks. WMAPE = sum |forecast - actual| / sum actual (lower is better). Bias = sum (forecast - actual) / sum actual (negative = under-forecast).';
ALTER TABLE testretail.gold.forecast_backtest_summary ALTER COLUMN segment              COMMENT 'Promo weeks or Non-promo weeks.';
ALTER TABLE testretail.gold.forecast_backtest_summary ALTER COLUMN legacy_wmape_instock COMMENT 'Legacy forecast WMAPE on in-stock weeks (fraction; 0.20 = 20%).';
ALTER TABLE testretail.gold.forecast_backtest_summary ALTER COLUMN new_wmape_instock    COMMENT 'Promotion-aware forecast WMAPE on in-stock weeks (fraction).';
ALTER TABLE testretail.gold.forecast_backtest_summary ALTER COLUMN legacy_bias_instock  COMMENT 'Legacy forecast bias on in-stock weeks (negative = under-forecast).';
ALTER TABLE testretail.gold.forecast_backtest_summary ALTER COLUMN new_bias_instock     COMMENT 'Promotion-aware forecast bias on in-stock weeks.';

-- Optional: these columns exist only if the ground-truth table was loaded in step 01.
-- If you skipped it, these two statements fail harmlessly; ignore the errors.
ALTER TABLE testretail.gold.forecast_backtest_summary ALTER COLUMN legacy_wmape_true COMMENT 'Legacy WMAPE vs simulated true demand (evaluation only).';
ALTER TABLE testretail.gold.forecast_backtest_summary ALTER COLUMN new_wmape_true    COMMENT 'Promotion-aware WMAPE vs simulated true demand (evaluation only).';
