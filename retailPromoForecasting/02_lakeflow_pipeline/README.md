# 02 · Lakeflow Spark Declarative Pipeline: bronze → silver → gold

Two SQL source files, run in this order by the pipeline engine (it works out the dependencies):

| File | Builds |
|---|---|
| `transformations/01_silver.sql` | `testretail.silver`: `dim_store`, `dim_product` (+ supplier), `dim_calendar`, `weather`, `promo_store` (promos expanded to stores), `store_sku_daily` (sales + inventory + legacy forecast), with data-quality expectations |
| `transformations/02_gold.sql` | `testretail.gold`: `promo_kpis_daily`, `revenue_vs_target_weekly`, `oos_root_cause_daily`, `promo_performance`, `supply_position_latest`, `forecast_features` |

## Create the pipeline (UI)

1. In your workspace, open the Git folder for this repo (or import the two `.sql` files).
2. **Jobs & Pipelines → Create → ETL pipeline**.
3. Settings:
   - **Name:** `retailx_medallion`
   - **Default catalog:** `testretail` · **Default schema:** `silver`
   - **Compute:** Serverless
   - **Source code:** add `02_lakeflow_pipeline/transformations/01_silver.sql` and `02_lakeflow_pipeline/transformations/02_gold.sql`
     (or point at the `transformations/` folder).
4. Click **Run pipeline** (full refresh). Runtime is about 5–10 minutes. Check the **Data quality** tab for expectation results.

`pipeline_settings.json` in this folder has the same settings as JSON. You can paste it in the pipeline's **JSON** settings view; replace `<REPO_PATH>` with the workspace path of this repo first.

The tables are written with fully qualified names (`testretail.silver.*`, `testretail.gold.*`), so a single pipeline publishes to both schemas.

## Optional: schedule it

For a "live" demo, add a pipeline schedule (for example daily) or make the pipeline a task in a Lakeflow Job ahead of the forecast notebook (step 03).
