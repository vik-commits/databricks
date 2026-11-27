# 06 · Genie space: "RetailX Promo Analyst"

The Genie space (shown as **Genie Agent** in newer workspaces) lets business users ask questions about promotions, revenue, availability and forecast accuracy in plain English. It shows up in **three places** in this demo:

| Where | How it's connected |
|---|---|
| Genie UI | Share the space with the meeting attendees |
| Dashboard (step 07) | **Ask Genie** button (link the existing space at publish) + the "Ask Genie" text widget on the *Promo Planning & Risk* page |
| What-if app (step 08) | **Ask RetailX Promo Analyst** tab, through the Genie Conversation API (app resource `genie-space`) |

Build it once, by hand, in about 15 minutes. Build it **before** the dashboard and the app, because both need its space ID.

## Prerequisites

- Steps 02, 03 and 05 have run (gold tables and `v_oos_risk_upcoming` exist).
- `06a_add_table_comments.sql` has run (adds column comments to the step-03 tables; Genie uses them).
- You have the Databricks SQL entitlement, **CAN USE** on a pro or serverless SQL warehouse, and **SELECT** on `testretail.gold` and `testretail.silver`.

## 1 · Create the space

1. Left sidebar → **Genie** → **New**.
2. **Title:** `RetailX Promo Analyst`
3. **Description:** `Ask about RetailX promotions: revenue vs. target, promo on-shelf availability, stockout root causes, forecast accuracy and upcoming promos at risk of stocking out. Data: pilot of 25 stores x 40 SKUs, Nov 2024 to Nov 2026 (synthetic).`
4. **SQL warehouse:** a serverless warehouse (the same one the dashboard and app use).

## 2 · Add data (Configure → Data → Add)

Add these tables (keep the list focused: Genie works best with a small, well-described set):

| Table | Why |
|---|---|
| `testretail.gold.promo_kpis_daily` | OSA, units, revenue, margin by day/region/category/promo flag |
| `testretail.gold.revenue_vs_target_weekly` | Actual vs. target revenue |
| `testretail.gold.oos_root_cause_daily` | Stockout root causes |
| `testretail.gold.promo_performance` | Per promo x store outcomes |
| `testretail.gold.v_oos_risk_upcoming` | Upcoming promos at risk of stocking out |
| `testretail.gold.planned_promo_forecast` | Planned promos: new forecast vs. legacy plan |
| `testretail.gold.forecast_backtest_summary` | Legacy vs. promotion-aware forecast accuracy |
| `testretail.gold.promo_aware_forecast` | Daily forecast, lost revenue estimates |
| `testretail.silver.dim_store` | Store names, regions, formats |
| `testretail.silver.dim_product` | Product names, categories, brands, suppliers |
| `testretail.silver.dim_calendar` | Quarters, weeks, holidays |

**Do not add** anything from `testretail.validation` (simulation ground truth) or `testretail.bronze`.

After adding, open each table under **Data** and check that **value sampling / entity matching** is on for the text columns people will name in questions: `region`, `category`, `subcategory`, `sku_name`, `store_name`, `promo_type`, `oos_root_cause`, `risk_level`.

## 3 · General instructions (Configure → Instructions → Text)

Paste this block as-is:

```text
You are the RetailX Promo Analyst. Audience: business leaders and planners. Answer briefly, lead with the number, then one line of context.

Data scope and dates
- Synthetic pilot: 25 stores, 40 SKUs, 3 categories (Beverages, Snacks, Household).
- Actuals run from 2024-11-04 to 2026-11-15 (the "as-of date"). Treat 2026-11-15 as "today".
- "Last quarter" means 2026-Q3. 2024-Q4 and 2026-Q4 are partial quarters: say so when they appear.
- "This week" / "next week" means the 7 / 8-14 days after 2026-11-15 (use days_to_start in v_oos_risk_upcoming).
- Planned promotions and forecasts run to 2027-01-31.

Definitions (always compute this way)
- On-shelf availability (OSA) = 1 - SUM(oos_days) / SUM(store_sku_days). Never average daily or weekly OSA values.
- Promo OSA uses on_promo = true rows; non-promo OSA uses on_promo = false.
- The OSA benchmark (best in class) is 97%.
- Revenue attainment = SUM(actual revenue) / SUM(target revenue) over the period. Never average weekly attainment.
- Stockout root-cause share = oos_days for the cause / all oos_days in the same filter.
- WMAPE = SUM(|forecast - actual|) / SUM(actual); lower is better. Bias = SUM(forecast - actual) / SUM(actual); negative = under-forecast.
- Recoverable revenue assumes promo OSA rises to 93% and 40% of lost sales are recovered by substitution (multiply lost revenue by 0.6).
- "Legacy forecast" = legacy_ewma_v3 (today's process). "New" / "promotion-aware" forecast = the ML model.

Formatting
- Show money in USD with thousands separators and no decimals. Show OSA, attainment, shares and WMAPE as percentages with one decimal.
- Use product names (sku_name) and store names (store_name) rather than IDs when you can.

Never use tables from the validation or bronze schemas.
```

## 4 · Example SQL queries (Configure → Instructions → SQL Queries)

Add the nine queries in `06b_example_sql_queries.sql`. For each one, paste the **Question** from the comment above it, then the SQL.

Queries 8 and 9 use a `:quarter` parameter. When you add them, set the parameter type to **String** with default `2026-Q3`. Genie marks answers from parameterized example queries as **Trusted**, which is good to point out to the business audience.

## 5 · Test with benchmark questions (Configure → Benchmarks)

Add these, run the benchmark, and fix instructions or examples until they pass. The expected values come from the seed-42 dataset in `data/raw`:

| Question | Expected answer (approx.) |
|---|---|
| What was promo OSA in 2025 vs. Q1–Q3 2026? | ~89% → ~78–81% |
| What share of promo stockouts in Q1–Q3 2026 were caused by under-forecasting? | ~71% (supplier ~17%, store execution ~12%) |
| What was revenue attainment in 2026-Q3? | ~92–97% |
| What share of target revenue comes from promotions? | ~61–63% |
| What is the legacy forecast's WMAPE on promo weeks? | ~20–22% in-stock |
| How much promo revenue could we recover per quarter at 93% OSA? | ~$260–270K |
| Which promotions should we fix this week? | List from `v_oos_risk_upcoming`, High risk, days_to_start 0–7 |
| Which regions had the lowest promo OSA last quarter? | Ranked list (Trusted) |

Also try the four starter questions the app shows:
"How did promo on-shelf availability change after January 2026?", "Why are we stocking out during promotions?", "Which categories are hurting most?", "Which promotions should we fix this week?"

## 6 · Share and copy the space ID

1. **Share** → add the meeting attendees (or a group) with **Can run**. Viewers also need SELECT on the tables, unless you rely on the dashboard's embedded credentials.
2. Copy the **space ID**: it's the long ID in the URL, `https://<workspace>/genie/rooms/<SPACE_ID>`, and also on the space's **About** tab.
   You'll use it in step 07 (dashboard link) and step 08 (app resource).

## Notes

- Genie spaces can't be exported as a file the same way dashboards can, which is why this step is a guide rather than code. Everything you need to paste is in this folder.
- Throughput in the UI is limited per workspace (about 20 questions per minute across all spaces). That is fine for a meeting, but don't load-test it during the demo.
- If you'd rather not maintain a separate space, the dashboard can auto-generate a companion Genie space at publish. The hand-built space above gives better answers because of the instructions and example SQL.
