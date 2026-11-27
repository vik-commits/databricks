# Databricks notebook source
# MAGIC %md
# MAGIC # 01 · Ingest raw CSVs into bronze Delta tables (RetailX)
# MAGIC
# MAGIC Reads the synthetic CSVs from the Unity Catalog volume created in step 00 and writes one bronze Delta table per file
# MAGIC to `testretail.bronze`. Optionally loads the simulation ground truth to `testretail.validation` (used **only** by
# MAGIC the backtest in step 03 to show that stockout-corrected demand works).
# MAGIC
# MAGIC **Before you run:** upload `data/raw/*.csv` to `/Volumes/testretail/raw/landing/` and
# MAGIC `data/raw/_validation_only/synthetic_true_demand.csv` to `/Volumes/testretail/raw/landing/_validation_only/`.
# MAGIC
# MAGIC Compute: serverless notebook or any UC-enabled cluster. Runtime: ~2–3 minutes.

# COMMAND ----------

dbutils.widgets.text("catalog", "testretail", "Catalog")
dbutils.widgets.text("landing_path", "/Volumes/testretail/raw/landing", "Volume path with the CSVs")
dbutils.widgets.dropdown("load_validation", "true", ["true", "false"], "Load ground truth (validation only)")

CATALOG = dbutils.widgets.get("catalog")
LANDING = dbutils.widgets.get("landing_path").rstrip("/")
LOAD_VALIDATION = dbutils.widgets.get("load_validation") == "true"

# COMMAND ----------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.bronze")

FILES = ["dim_store", "dim_product", "dim_supplier", "dim_calendar", "fact_weather",
         "promo_calendar", "fact_sales_daily", "fact_inventory_daily",
         "fact_legacy_forecast_daily", "revenue_targets_weekly"]

for f in FILES:
    (spark.read.option("header", True).option("inferSchema", True)
        .csv(f"{LANDING}/{f}.csv")
        .write.mode("overwrite").option("overwriteSchema", "true")
        .saveAsTable(f"{CATALOG}.bronze.{f}"))
    print(f"loaded {CATALOG}.bronze.{f}: {spark.table(f'{CATALOG}.bronze.{f}').count():,} rows")

# COMMAND ----------

# MAGIC %md ### Optional: simulation ground truth (evaluation only)

# COMMAND ----------

if LOAD_VALIDATION:
    path = f"{LANDING}/_validation_only/synthetic_true_demand.csv"
    try:
        spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.validation")
        (spark.read.option("header", True).option("inferSchema", True).csv(path)
            .write.mode("overwrite").option("overwriteSchema", "true")
            .saveAsTable(f"{CATALOG}.validation.synthetic_true_demand"))
        spark.sql(f"""COMMENT ON TABLE {CATALOG}.validation.synthetic_true_demand IS
          'Simulation ground truth (true demand before stockouts). Evaluation only: do not use for training, dashboards or Genie.'""")
        print(f"loaded {CATALOG}.validation.synthetic_true_demand")
    except Exception as e:
        print(f"skipped ground truth ({e}). Step 03 still runs; its backtest then uses in-stock days only.")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Quick check
# MAGIC Expected rows: 25 stores, 40 SKUs, 6 suppliers, 819 calendar days, 742,000 rows in each daily fact table.

# COMMAND ----------

display(spark.sql(f"""
  SELECT 'dim_store' t, COUNT(*) n FROM {CATALOG}.bronze.dim_store UNION ALL
  SELECT 'dim_product', COUNT(*) FROM {CATALOG}.bronze.dim_product UNION ALL
  SELECT 'fact_sales_daily', COUNT(*) FROM {CATALOG}.bronze.fact_sales_daily UNION ALL
  SELECT 'fact_inventory_daily', COUNT(*) FROM {CATALOG}.bronze.fact_inventory_daily UNION ALL
  SELECT 'promo_calendar', COUNT(*) FROM {CATALOG}.bronze.promo_calendar"""))
# Next: create and run the Lakeflow pipeline in 02_lakeflow_pipeline/.
