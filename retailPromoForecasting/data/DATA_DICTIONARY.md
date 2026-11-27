# RetailX synthetic dataset: data dictionary

Synthetic, fictional data for the RetailX demo. It covers a **pilot scope of 25 stores × 40 SKUs × 3 categories (Beverages, Snacks, Household)**, with daily history from **2024-11-04 to 2026-11-15** (742,000 store-SKU-days), plus a promo calendar and weather through **2027-01-31** for forward forecasting and what-if analysis.

## The story the data tells

| Scenario claim | In the data (Q1–Q3 2026) |
|---|---|
| Revenue declined and fell short of target over the trailing three quarters | Target attainment 92–97% (vs. ~98–103% in 2025); revenue down 1–3.5% YoY each quarter |
| Market demand and pricing ruled out | True demand is flat (+1%/yr); regular prices and promo depth are unchanged |
| Promotions are about 60% of target revenue | 61–63% |
| Promo on-shelf availability about 80% (vs. 97%+ best-in-class) | 78–81% (was ~89% in 2025); non-promo ~96% |
| About 70% of promo out-of-stocks caused by under-forecasting | 71% under-forecast, 17% supplier shortfall, 12% store execution |
| WMAPE above 20%, negative bias | Weekly store-SKU promo WMAPE 21.9%, bias −7% vs. sales (−20% vs. true demand) |
| ~$270K recoverable revenue per quarter | ~$264K/qtr if promo OSA rises to 93% (assuming 40% of lost sales are recovered through substitution) |

**Why it happened (built into the simulation):**
1. After holiday-2025 overstock (the legacy forecast over-forecast promos in Q4 2025), RetailX launched an **inventory reduction initiative in January 2026**. Planners cut the legacy promo lift assumptions and safety stock.
2. The **legacy forecast** (`legacy_ewma_v3`) uses a single lift factor per category. It ignores discount depth, endcap display, circular/feature ads, weather and holidays, and adds planner override error per promotion.
3. The legacy baseline learns from **censored sales**: stockout days look like low demand, which pulls the forecast down further (a feedback loop).
4. Non-forecast causes, which a better forecast cannot fix: supplier short-shipments and store execution (stock in the backroom, shelf empty).

This gives a promotion-aware model clear signal to beat the legacy forecast: discount depth, display, feature ads, weather, holidays, post-promo dip, cannibalization within a subcategory, and stockout-corrected demand.

## Tables

| File | Grain | Rows | Use in demo |
|---|---|---|---|
| `dim_store.csv` | store | 25 | Region, format, city |
| `dim_product.csv` | SKU | 40 | Category, subcategory, brand, price, cost, case pack, supplier |
| `dim_supplier.csv` | supplier | 6 | Lead time, contract fill rate |
| `dim_calendar.csv` | day | 819 | Quarters, weeks, holidays (through Jan 2027) |
| `fact_weather.csv` | region × day | 4,095 | Temperature, normal temperature, precipitation (forecasting causal) |
| `promo_calendar.csv` | promo event | 2,172 | SKU, region scope (`ALL` or a region), dates, type, discount, display, feature ad, status (`Completed` / `Active` / `Planned`) |
| `fact_sales_daily.csv` | store × SKU × day | 742,000 | Units, regular and selling price, net revenue, promo flag and ID |
| `fact_inventory_daily.csv` | store × SKU × day | 742,000 | On-hand open/close, receipts, on-order, `oos_flag`, `oos_root_cause` |
| `fact_legacy_forecast_daily.csv` | store × SKU × day | 742,000 | Current forecast (3-day lag): the baseline your model must beat |
| `revenue_targets_weekly.csv` | week × category | 318 | Promo, non-promo and total revenue targets |
| `_validation_only/synthetic_true_demand.csv` | store × SKU × day | 742,000 | **Simulation ground truth. Do not use for training, the dashboard or Genie.** Use it only to show that demand unconstraining works. |

### Key columns
- `oos_flag`: demand that day exceeded what was on the shelf (any unmet demand).
- `oos_root_cause`: `under_forecast`, `supplier_shortfall` (a short-shipped order arrived in the last 3 days) or `store_execution` (stock in the building but not on the shelf).
- `on_order`: units ordered but not yet received. Use it with `on_hand_close` and upcoming `Planned` promos for **OOS-risk alerts**.
- `discount_pct`: fraction off regular price (0.25 = 25% off). `promo_price = regular_price × (1 − discount_pct)`.

## Loading into Databricks

Follow the numbered steps in the top-level README: `00_setup` creates the catalog, schemas and the `testretail.raw.landing` volume; upload `raw/*.csv` there (and `raw/_validation_only/synthetic_true_demand.csv` into a `_validation_only/` subfolder); `01_ingest_bronze.py` writes the bronze Delta tables; the Lakeflow pipeline in `02_lakeflow_pipeline` builds silver and gold.

## How each demo component uses the data

- **Dashboard:** target vs. actual by quarter/category; promo vs. non-promo OSA trend (watch it drop in Jan 2026); OOS root-cause mix; lost-revenue estimate; legacy forecast accuracy (WMAPE, bias).
- **Genie:** "Which regions had the lowest promo OSA last quarter?", "What share of promo stockouts were caused by under-forecasting?", "Which SKUs missed revenue target most in Q3 2026?"
- **Forecasting model:** train on sales + promo features + weather + calendar; correct the history for stockouts (treat `oos_flag` days as censored); backtest on Q1–Q3 2026 promos against `fact_legacy_forecast_daily`; forecast the `Planned` promos through Jan 2027.
- **What-if app:** for a planned promo, change discount, display, feature ad or stock build → model forecast → projected OSA, revenue and margin (use `unit_cost`).
- **Alerts:** flag store-SKUs where `on_hand_close + on_order` is below forecast demand for a promo starting within the lead time.

## Regenerating

```bash
cd data/generator
pip install numpy pandas
python generate_retailx_data.py --out ../raw --seed 42   # overwrites data/raw
python check_calibration.py ../raw                        # reprints the calibration tables
```
Calibration settings (promo frequency, legacy lift assumptions, safety stock, supplier short-ship rate, store-execution rate, demand scale) are at the top of the script. Changing `--seed` gives a different but similarly calibrated dataset.
