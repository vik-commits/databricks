# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # 04 · Serve the forecast model (Model Serving)
# MAGIC Creates a serverless endpoint for `testretail.ml.promo_demand_forecast@champion`, then sends a test scenario.
# MAGIC The what-if app (step 8) calls this endpoint. You can do the same in the UI: **Serving → Create serving endpoint**.

# COMMAND ----------

# MAGIC %pip install --quiet --upgrade databricks-sdk

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# DBTITLE 1,Create or update the endpoint
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import EndpointCoreConfigInput, ServedEntityInput
from mlflow import MlflowClient
import mlflow

MODEL_NAME = "testretail.ml.promo_demand_forecast"
ENDPOINT = "retailx-promo-forecast"

mlflow.set_registry_uri("databricks-uc")
version = MlflowClient().get_model_version_by_alias(MODEL_NAME, "champion").version
w = WorkspaceClient()

config = EndpointCoreConfigInput(name=ENDPOINT, served_entities=[ServedEntityInput(
    entity_name=MODEL_NAME, entity_version=str(version),
    workload_size="Small", scale_to_zero_enabled=True)])

existing = [e.name for e in w.serving_endpoints.list()]
if ENDPOINT in existing:
    w.serving_endpoints.update_config_and_wait(name=ENDPOINT, served_entities=config.served_entities)
else:
    w.serving_endpoints.create_and_wait(name=ENDPOINT, config=config)
print(f"{ENDPOINT} serving {MODEL_NAME} v{version}")
# First creation takes ~10-20 minutes while the container builds.

# COMMAND ----------

# Test: a 7-day, 25%-off promo with an endcap display for one SKU in one store
dates = [f"2026-12-{d:02d}" for d in range(7, 14)]
records = [{"store_id": "S001", "sku_id": "P0001", "date": d, "discount_pct": 0.25,
            "display_flag": True, "feature_ad_flag": False, "promo_day_idx": i + 1, "promo_length": 7,
            "temp_dev": 0.0, "precip_in": 0.0, "n_subcat_promos": 0, "days_since_promo_end": 99.0}
           for i, d in enumerate(dates)]
resp = w.serving_endpoints.query(name=ENDPOINT, dataframe_records=records)
print([round(p["forecast_units"], 1) for p in resp.predictions])

# COMMAND ----------

# MAGIC %md
# MAGIC **Tip for the demo:** scale-to-zero saves cost, but the first request after idle time takes a minute or two.
# MAGIC Send a warm-up request (re-run the cell above) 10 minutes before the meeting.