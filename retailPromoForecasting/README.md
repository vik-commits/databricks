<p align="left"><img src="08_whatif_app/assets/retailx_logo.png" alt="RetailX" height="56"></p>

# RetailX · Promotion-Aware Demand Forecasting on Databricks

An end-to-end demo for **RetailX Inc.**: why promo revenue is missing target, and how a promotion-aware forecast, OOS-risk alerts, an executive dashboard, a Genie agent and a what-if app fix it on the Databricks Data Intelligence Platform.

> All data is **synthetic and fictional**: a pilot of 25 stores × 40 SKUs × 3 categories, Nov 2024 to Nov 2026, with promotions planned to Jan 2027.

## The business story

| What leaders see | What the data shows (Q1–Q3 2026) |
|---|---|
| Revenue below target for three quarters | Attainment 92–97%, down 1–3.5% YoY, while true demand and prices are flat |
| Promotions drive the plan | Promotions are ~60% of target revenue |
| Shelves empty during promos | Promo on-shelf availability (OSA) ~80% vs. 97% best in class (non-promo ~96%) |
| Root cause | ~70% of promo stockouts come from **under-forecasting** (legacy forecast WMAPE > 20%, negative bias) |
| Prize | ~**$265K recoverable revenue per quarter** in the pilot if promo OSA reaches 93% |

The fix: a promotion-aware ML forecast (discount depth, display, ads, weather, holidays, stockout-corrected demand), served in real time to planners, with proactive risk alerts and natural-language Q&A.

## Architecture

```mermaid
flowchart LR
  A[CSV files<br/>data/raw] -->|00 · upload| V[(UC Volume<br/>testretail.raw.landing)]
  V -->|01 · notebook| B[(Bronze<br/>Delta tables)]
  B -->|02 · Lakeflow pipeline| S[(Silver<br/>conformed + DQ)]
  S --> G[(Gold<br/>KPIs, features)]
  G -->|03 · MLflow + UC| M["Model<br/>promo_demand_forecast@champion"]
  M --> G2[(Gold<br/>forecasts, backtest)]
  M -->|04| E[Model Serving<br/>retailx-promo-forecast]
  G2 -->|05| R[OOS-risk view<br/>+ SQL alert]
  G & G2 & R -->|06| GN[Genie space<br/>RetailX Promo Analyst]
  G & G2 & R -->|07| D[AI/BI dashboard<br/>Executive Control Tower]
  GN -.Ask Genie.-> D
  E & GN & G2 -->|08| APP[Databricks App<br/>What-If Promo Planner]
```

## Repository layout and run order

Folders and files are numbered in the order you run them.

| Step | Path | Type | What it does | Runtime |
|---|---|---|---|---|
| — | `data/` | Data | Synthetic CSVs (`raw/`), generator, data dictionary | — |
| 00 | `00_setup/00_create_catalog_schemas_volume.sql` | SQL editor | Catalog `testretail`, schemas, landing volume. **Then upload `data/raw`** | 1 min |
| 01 | `01_ingest_bronze.py` | Notebook | CSV → bronze Delta tables (+ optional ground truth) | 2–3 min |
| 02 | `02_lakeflow_pipeline/` | Lakeflow pipeline | Bronze → silver → gold, with data-quality expectations | 5–10 min |
| 03 | `03_forecast_model.py` | Notebook | Backtest, train, register model in UC, write forecast tables | 5–10 min |
| 04 | `04_create_serving_endpoint.py` | Notebook | Serverless Model Serving endpoint + test call | 10–20 min (first time) |
| 05 | `05_alerts/05_create_oos_risk_view.sql` | SQL editor + UI | `gold.v_oos_risk_upcoming` view and an OOS-risk alert | 2 min |
| 06 | `06_genie_space/` | SQL editor + UI guide | Table comments, then build the Genie space (instructions, example SQL, benchmarks) | 15 min |
| 07 | `07_dashboard/07_deploy_dashboard.py` | Notebook | Import + publish the AI/BI dashboard, link Genie | 2 min |
| 08 | `08_whatif_app/` | Databricks App | Deploy the What-If Promo Planner, grant permissions | 5–10 min |

```
retailx-promo-forecasting/
├── README.md
├── data/
│   ├── DATA_DICTIONARY.md              # tables, columns, story calibration
│   ├── raw/                            # 10 CSVs to upload (+ _validation_only/ ground truth)
│   └── generator/                      # generate_retailx_data.py, check_calibration.py
├── 00_setup/00_create_catalog_schemas_volume.sql
├── 01_ingest_bronze.py
├── 02_lakeflow_pipeline/
│   ├── README.md
│   ├── pipeline_settings.json
│   └── transformations/01_silver.sql, 02_gold.sql
├── 03_forecast_model.py
├── 04_create_serving_endpoint.py
├── 05_alerts/
│   ├── README.md
│   └── 05_create_oos_risk_view.sql
├── 06_genie_space/
│   ├── README.md                       # step-by-step Genie space build
│   ├── 06a_add_table_comments.sql
│   └── 06b_example_sql_queries.sql
├── 07_dashboard/
│   ├── README.md
│   ├── 07_deploy_dashboard.py
│   └── RetailX_Executive_Control_Tower.lvdash.json
└── 08_whatif_app/
    ├── README.md
    ├── app.py, app.yaml, requirements.txt, assets/
    └── 08b_grant_app_permissions.sql
```

## Prerequisites

- A Databricks workspace with **Unity Catalog**, **serverless** compute (notebooks, pipelines, SQL warehouse, Model Serving) and **Databricks Apps** enabled.
- Permission to create a catalog (or an existing catalog with `CREATE SCHEMA`), and to create serving endpoints, Genie spaces, dashboards and apps.
- A **serverless SQL warehouse** (used by the dashboard, Genie and the app).
- Optional: [Databricks CLI](https://docs.databricks.com/dev-tools/cli/) for uploading data and deploying the app from your laptop.

## Quick start

### 1 · Get the code into the workspace
**Workspace → Create → Git folder**, paste this repo's GitHub URL. All notebooks below run from that Git folder.

### 2 · Step 00: catalog, schemas, volume, data upload
Run `00_setup/00_create_catalog_schemas_volume.sql` in the SQL editor. Then upload the data:

- **UI:** Catalog Explorer → `testretail` → `raw` → `landing` → **Upload to this volume**: the 10 CSVs from `data/raw/`. Create a folder `_validation_only` in the volume and upload `data/raw/_validation_only/synthetic_true_demand.csv` there.
- **CLI:**
  ```bash
  databricks fs cp -r ./data/raw dbfs:/Volumes/testretail/raw/landing --overwrite
  ```

### 3 · Steps 01–04: data, pipeline, model, endpoint
1. Run `01_ingest_bronze.py` (serverless). Defaults: catalog `testretail`, path `/Volumes/testretail/raw/landing`.
2. Create and run the pipeline: see `02_lakeflow_pipeline/README.md`.
3. Run `03_forecast_model.py`. Look for the backtest table: promo-week WMAPE drops from ~20% (legacy) to ~13% (promotion-aware).
4. Run `04_create_serving_endpoint.py`. The first creation takes 10–20 minutes.

### 4 · Steps 05–06: risk view, alert, Genie
5. Run `05_alerts/05_create_oos_risk_view.sql`; optionally set up the alert (`05_alerts/README.md`).
6. Run `06_genie_space/06a_add_table_comments.sql`, then build the Genie space by following `06_genie_space/README.md`. **Copy the space ID.**

### 5 · Steps 07–08: dashboard and app
7. Run `07_dashboard/07_deploy_dashboard.py` with the `genie_space_id` widget set, then link the Genie space at publish (last cell).
8. Deploy the app from `08_whatif_app/` and run `08b_grant_app_permissions.sql` for its service principal (`08_whatif_app/README.md`).

## Running the demo

Suggested flow for business leaders, the CTO and VP Engineering (~20 minutes):

1. **Dashboard · Revenue vs Target** (business): attainment gap, promo share of plan.
2. **Dashboard · On-Shelf Availability**: promo OSA falls in Jan 2026; root cause is mostly under-forecasting; the recoverable-revenue bar shows the size of the prize.
3. **Dashboard · Forecast Accuracy** (technical): legacy vs promotion-aware WMAPE and bias; mention censored-demand training and MLflow / Unity Catalog lineage.
4. **Ask Genie** (from the dashboard or the app): "Which promotions should we fix this week?"
5. **What-If Promo Planner**: pick the most under-planned promo, try a deeper discount vs. a stock build, compare OSA, revenue and margin.
6. **Alert**: the same risk surfaces proactively every morning.
7. **Under the hood** (VP Engineering): Lakeflow pipeline graph and expectations, UC lineage from CSV to app, serverless everywhere.

**Before the meeting:** warm up the serving endpoint (re-run the last code cell in step 04) and open the app once about 10 minutes ahead, since scale-to-zero cold starts take a minute or two.

## Using a different catalog

Everything defaults to the catalog `testretail`. To use another name (for example `retailx`), replace it across the repo before importing:

```bash
grep -rl testretail --include=*.sql --include=*.py --include=*.yaml --include=*.json . \
  | xargs sed -i 's/testretail/retailx/g'        # macOS: sed -i '' 's/testretail/retailx/g'
```
Also set the pipeline's **default catalog** to the new name.

## Cost and cleanup

Everything runs on serverless and scales to zero, but to remove the demo completely:

1. Delete the app (`Compute → Apps`), the serving endpoint `retailx-promo-forecast`, the pipeline `retailx_medallion`, the dashboard, the Genie space and the SQL alert.
2. Drop the data and model: `DROP CATALOG testretail CASCADE;`

## Notes

- `data/raw/_validation_only/synthetic_true_demand.csv` is simulation ground truth. Use it only to evaluate the backtest; never for training, the dashboard or Genie.
- Regenerate the data with another seed: see `data/DATA_DICTIONARY.md` → *Regenerating*.
- Synthetic data, illustrative results. Figures quoted above come from the seed-42 dataset in this repo.
