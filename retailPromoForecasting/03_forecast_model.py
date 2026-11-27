# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # 03 · Promotion-aware demand forecast (RetailX)
# MAGIC
# MAGIC **What this notebook does**
# MAGIC 1. Reads `testretail.gold.forecast_features` (built by the pipeline in step 2).
# MAGIC 2. **Backtests** a promotion-aware model: trains on history up to 2025-12-31, tests on Q1–Q3 2026, compares with the legacy forecast.
# MAGIC 3. Trains the final model on all history, logs it with **MLflow** and registers it in **Unity Catalog** as `testretail.ml.promo_demand_forecast` (alias `champion`).
# MAGIC 4. Writes gold tables for the dashboard, Genie, alerts and the what-if app.
# MAGIC
# MAGIC **Key modeling choice:** stockout days are *censored* (sales stop when the shelf is empty), so the model trains only on in-stock days. That is what breaks the legacy forecast's feedback loop.
# MAGIC
# MAGIC Compute: serverless notebook or Databricks Runtime ML 15.4 LTS+. Runtime: about 5–10 minutes.

# COMMAND ----------

# MAGIC %pip install --quiet "mlflow>=2.16" "scikit-learn>=1.4"

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

CATALOG = "testretail"
TRAIN_END = "2025-12-31"
TEST_START, TEST_END = "2026-01-01", "2026-09-30"
HISTORY_END = "2026-11-15"
MODEL_NAME = f"{CATALOG}.ml.promo_demand_forecast"
# MLflow experiment in your home folder (set to "" to use the notebook's default experiment)
_user = spark.sql("SELECT current_user()").first()[0]
EXPERIMENT = f"/Users/{_user}/retailx_promo_forecast"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.ml")

# COMMAND ----------

# MAGIC %md ## 1 · Shared feature and model logic

# COMMAND ----------

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

CAT_COLS = ["store_id", "sku_id", "category", "subcategory", "region", "store_format", "holiday_name"]
NUM_COLS = ["base_units", "dow", "month", "week_of_year", "is_holiday", "temp_dev", "precip_in",
            "on_promo", "discount_pct", "display_flag", "feature_ad_flag", "promo_day_idx",
            "promo_length", "days_since_promo_end", "n_subcat_promos", "regular_price"]
FEATURES = NUM_COLS + CAT_COLS


def compute_base(train):
    """Baseline demand per store x SKU x weekday from clean history only:
    not on promo, not a stockout (censored) day, not a holiday, more than 7 days after a promo."""
    clean = train[(train.on_promo == 0) & (train.oos_flag == 0) & (train.is_holiday == 0)
                  & ((train.days_since_promo_end.isna()) | (train.days_since_promo_end > 7))]
    base = clean.groupby(["store_id", "sku_id", "dow"]).units_sold.mean().rename("base_units").reset_index()
    fallback = clean.groupby(["store_id", "sku_id"]).units_sold.mean().rename("base_fb").reset_index()
    return base, fallback


def to_flags(df):
    x = df.copy()
    for c in ["on_promo", "display_flag", "feature_ad_flag", "is_holiday", "oos_flag"]:
        if c in x:
            x[c] = x[c].fillna(False).astype(int)
    return x


def prepare(df, base, fallback, categories=None):
    """Turn forecast_features rows into a model matrix."""
    x = to_flags(df)
    x["discount_pct"] = x.discount_pct.fillna(0.0).astype(float)
    x["promo_day_idx"] = x.promo_day_idx.fillna(0)
    x["promo_length"] = x.promo_length.fillna(0)
    x["days_since_promo_end"] = x.days_since_promo_end.fillna(99).clip(upper=99)
    x["n_subcat_promos"] = x.n_subcat_promos.fillna(0)
    x["temp_dev"] = x.temp_dev.fillna(0.0).astype(float)
    x["precip_in"] = x.precip_in.fillna(0.0).astype(float)
    x["holiday_name"] = x.holiday_name.fillna("none")
    x = x.drop(columns=[c for c in ["base_units", "base_fb"] if c in x])
    x = x.merge(base, on=["store_id", "sku_id", "dow"], how="left").merge(fallback, on=["store_id", "sku_id"], how="left")
    x["base_units"] = x.base_units.fillna(x.base_fb).fillna(1.0)
    cats = categories or {c: sorted(x[c].astype(str).unique()) for c in CAT_COLS}
    for c in CAT_COLS:
        x[c] = pd.Categorical(x[c].astype(str), categories=cats[c])
    return x, cats


def fit(train_x, seed=7):
    """Poisson gradient boosting, trained on in-stock days only (stockout days hide true demand)."""
    m = train_x[train_x.oos_flag == 0]
    model = HistGradientBoostingRegressor(loss="poisson", learning_rate=0.06, max_iter=600,
                                          max_leaf_nodes=48, min_samples_leaf=60, l2_regularization=1.0,
                                          categorical_features="from_dtype", random_state=seed)
    model.fit(m[FEATURES], m.units_sold)
    return model


def wmape(pred, actual):
    return float(np.abs(pred - actual).sum() / actual.sum())


def bias(pred, actual):
    return float((pred - actual).sum() / actual.sum())

# COMMAND ----------

# MAGIC %md ## 2 · Load features

# COMMAND ----------

ff = spark.table(f"{CATALOG}.gold.forecast_features").toPandas()
ff["date"] = pd.to_datetime(ff["date"])
ff["week_start"] = pd.to_datetime(ff["week_start"])
for c in ["dow", "month", "week_of_year"]:
    ff[c] = ff[c].astype(int)
hist = to_flags(ff[ff.units_sold.notna()])
future = ff[ff.date > HISTORY_END].copy()
print(f"history rows {len(hist):,} | future rows {len(future):,} | stockout share {hist.oos_flag.mean():.1%}")

# Optional: simulation ground truth, if you loaded _validation_only/synthetic_true_demand.csv
# into testretail.validation.synthetic_true_demand (step 01 does this). Used ONLY for evaluation, never for training.
try:
    truth = spark.table(f"{CATALOG}.validation.synthetic_true_demand").select("date", "store_id", "sku_id", "true_demand_units").toPandas()
    truth["date"] = pd.to_datetime(truth["date"])
    print("ground truth found: backtest will also report accuracy vs true demand")
except Exception:
    truth = None
    print("no ground-truth table: backtest uses in-stock days only")

# COMMAND ----------

# MAGIC %md ## 3 · Backtest: train to 2025-12-31, test Q1–Q3 2026

# COMMAND ----------

train = hist[hist.date <= TRAIN_END]
test = hist[(hist.date >= TEST_START) & (hist.date <= TEST_END)]
if truth is not None:
    test = test.merge(truth, on=["date", "store_id", "sku_id"], how="left")
base_bt, fb_bt = compute_base(train)
train_x, cats_bt = prepare(train, base_bt, fb_bt)
test_x, _ = prepare(test, base_bt, fb_bt, cats_bt)
bt_model = fit(train_x)
test_x["new_forecast_units"] = bt_model.predict(test_x[FEATURES])
if truth is None:
    test_x["true_demand_units"] = np.nan

wk = (test_x.groupby(["week_start", "store_id", "region", "sku_id", "category"], observed=True)
      .agg(promo_week=("on_promo", "max"), oos_days=("oos_flag", "sum"), units_sold=("units_sold", "sum"),
           legacy_forecast_units=("legacy_forecast_units", "sum"), new_forecast_units=("new_forecast_units", "sum"),
           true_demand_units=("true_demand_units", "sum"))
      .reset_index())
wk = wk.astype({"store_id": str, "region": str, "sku_id": str, "category": str})
if truth is None:
    wk["true_demand_units"] = np.nan

rows = []
for label, sub in [("Promo weeks", wk[wk.promo_week == 1]), ("Non-promo weeks", wk[wk.promo_week == 0])]:
    instock = sub[sub.oos_days == 0]
    r = {"segment": label,
         "legacy_wmape_instock": wmape(instock.legacy_forecast_units, instock.units_sold),
         "new_wmape_instock": wmape(instock.new_forecast_units, instock.units_sold),
         "legacy_bias_instock": bias(instock.legacy_forecast_units, instock.units_sold),
         "new_bias_instock": bias(instock.new_forecast_units, instock.units_sold)}
    if truth is not None:
        r.update(legacy_wmape_true=wmape(sub.legacy_forecast_units, sub.true_demand_units),
                 new_wmape_true=wmape(sub.new_forecast_units, sub.true_demand_units),
                 legacy_bias_true=bias(sub.legacy_forecast_units, sub.true_demand_units),
                 new_bias_true=bias(sub.new_forecast_units, sub.true_demand_units))
    rows.append(r)
backtest_summary = pd.DataFrame(rows)
display(backtest_summary.round(3))
# Expected (seed 42 data): promo weeks WMAPE in-stock ~20% legacy -> ~13% new; vs true demand ~32% -> ~15%.

# COMMAND ----------

# Save the backtest for the dashboard (weekly store x SKU, Q1-Q3 2026)
spark.createDataFrame(wk.astype({"promo_week": bool})).write.mode("overwrite").option("overwriteSchema", "true") \
    .saveAsTable(f"{CATALOG}.gold.forecast_backtest_weekly")
spark.createDataFrame(backtest_summary).write.mode("overwrite").option("overwriteSchema", "true") \
    .saveAsTable(f"{CATALOG}.gold.forecast_backtest_summary")
spark.sql(f"COMMENT ON TABLE {CATALOG}.gold.forecast_backtest_weekly IS 'Backtest Q1-Q3 2026, store x SKU x week: legacy vs promotion-aware forecast vs actual units. Compare on weeks with oos_days = 0 (in-stock) or against true_demand_units when present.'")

# COMMAND ----------

# MAGIC %md ## 4 · Final model on all history, logged and registered in Unity Catalog

# COMMAND ----------

# DBTITLE 1,Final model cell
import mlflow, sklearn, cloudpickle
from mlflow.models import infer_signature

base_all, fb_all = compute_base(hist)
hist_x, cats_all = prepare(hist, base_all, fb_all)
final_model = fit(hist_x)

stores = spark.table(f"{CATALOG}.silver.dim_store").select("store_id", "region", "store_format").toPandas()
products = spark.table(f"{CATALOG}.silver.dim_product").select("sku_id", "category", "subcategory", "regular_price").toPandas()
holidays = (spark.table(f"{CATALOG}.silver.dim_calendar").where("is_holiday")
            .select("date", "holiday_name").toPandas())
holidays = {str(d)[:10]: n for d, n in zip(holidays.date, holidays.holiday_name)}

# DataFrames from .toPandas() carry Spark query-plan metrics in .attrs, which reference pyspark
# and make Model Serving fail to unpickle the model. Drop them before packaging.
for df in (base_all, fb_all, stores, products):
    df.attrs = {}


class PromoForecaster(mlflow.pyfunc.PythonModel):
    """Takes simple scenario rows (store, SKU, date, promo settings) and returns forecast units per row.
    Store/product attributes, baseline demand and holidays are packaged with the model."""
    def __init__(self, model, cats, base, fallback, stores, products, holidays):
        self.model, self.cats, self.base, self.fallback = model, cats, base, fallback
        self.stores, self.products, self.holidays = stores, products, holidays

    def predict(self, context, model_input, params=None):
        x = model_input.copy()
        d = pd.to_datetime(x["date"])
        x["dow"] = (d.dt.dayofweek + 1) % 7 + 1          # Spark DAYOFWEEK: 1 = Sunday
        x["month"] = d.dt.month
        x["week_of_year"] = d.dt.isocalendar().week.astype(int).values
        x["holiday_name"] = d.dt.strftime("%Y-%m-%d").map(self.holidays)
        x["is_holiday"] = x.holiday_name.notna()
        x = x.merge(self.stores, on="store_id", how="left").merge(self.products, on="sku_id", how="left")
        for c, default in [("temp_dev", 0.0), ("precip_in", 0.0), ("n_subcat_promos", 0), ("days_since_promo_end", np.nan)]:
            if c not in x:
                x[c] = default
        x["on_promo"] = (x.discount_pct.fillna(0) > 0) | x.display_flag.fillna(False).astype(bool) | x.feature_ad_flag.fillna(False).astype(bool)
        xm, _ = prepare(x, self.base, self.fallback, self.cats)
        return pd.DataFrame({"forecast_units": self.model.predict(xm[FEATURES])})


wrapped = PromoForecaster(final_model, cats_all, base_all, fb_all, stores, products, holidays)
example = pd.DataFrame({
    "store_id": ["S001", "S001"], "sku_id": ["P0001", "P0001"], "date": ["2026-12-07", "2026-12-08"],
    "discount_pct": [0.25, 0.25], "display_flag": [True, True], "feature_ad_flag": [False, False],
    "promo_day_idx": [1, 2], "promo_length": [7, 7],
    "temp_dev": [0.0, 0.0], "precip_in": [0.0, 0.0], "n_subcat_promos": [0, 0], "days_since_promo_end": [99.0, 99.0]})  # 99 = no recent promo
sig = infer_signature(example, wrapped.predict(None, example))

mlflow.set_registry_uri("databricks-uc")
if EXPERIMENT:
    mlflow.set_experiment(EXPERIMENT)
with mlflow.start_run(run_name="promo_aware_hgb_poisson") as run:
    mlflow.log_params({"model": "HistGradientBoostingRegressor", "loss": "poisson", "train_rows_instock": int((hist_x.oos_flag == 0).sum()),
                       "features": ",".join(FEATURES), "censoring": "stockout days excluded"})
    for _, r in backtest_summary.iterrows():
        seg = "promo" if r.segment.startswith("Promo") else "nonpromo"
        for k, v in r.items():
            if k != "segment" and pd.notna(v):
                mlflow.log_metric(f"backtest_{seg}_{k}", float(v))
    info = mlflow.pyfunc.log_model(
        artifact_path="model", python_model=wrapped, signature=sig, input_example=example,
        registered_model_name=MODEL_NAME,
        pip_requirements=[f"mlflow=={mlflow.__version__}", f"scikit-learn=={sklearn.__version__}",
                          f"pandas=={pd.__version__}", f"numpy=={np.__version__}", f"cloudpickle=={cloudpickle.__version__}"])

from mlflow import MlflowClient
client = MlflowClient()
version = max(int(v.version) for v in client.search_model_versions(f"name='{MODEL_NAME}'"))
client.set_registered_model_alias(MODEL_NAME, "champion", version)
print(f"Registered {MODEL_NAME} version {version} as @champion")

# COMMAND ----------

# MAGIC %md ## 5 · Score history and planning horizon; write gold tables

# COMMAND ----------

all_x, _ = prepare(ff, base_all, fb_all, cats_all)
all_x["forecast_units"] = final_model.predict(all_x[FEATURES])

fcst = all_x[["date", "store_id", "region", "sku_id", "category", "on_promo", "promo_id", "forecast_units",
              "units_sold", "oos_flag", "legacy_forecast_units", "selling_price", "regular_price", "discount_pct"]].copy()
fcst = fcst.astype({"store_id": str, "region": str, "sku_id": str, "category": str})
fcst["on_promo"] = fcst.on_promo.astype(bool)
fcst["oos_flag"] = fcst.oos_flag.astype(bool)
fcst["is_history"] = fcst.date <= HISTORY_END
fcst["model_version"] = str(version)
fcst["price"] = np.where(fcst.is_history, fcst.selling_price, fcst.regular_price * (1 - fcst.discount_pct.fillna(0)))
# Lost sales on stockout days: modeled demand minus what was sold. Stockout days were never used for training.
fcst["lost_units_est"] = np.where(fcst.is_history & fcst.oos_flag, np.maximum(fcst.forecast_units - fcst.units_sold, 0), 0.0)
fcst["lost_revenue_est"] = fcst.lost_units_est * fcst.price.fillna(0)
fcst = fcst.drop(columns=["selling_price"])
fcst["date"] = fcst.date.dt.date

spark.createDataFrame(fcst).write.mode("overwrite").option("overwriteSchema", "true") \
    .saveAsTable(f"{CATALOG}.gold.promo_aware_forecast")
spark.sql(f"""COMMENT ON TABLE {CATALOG}.gold.promo_aware_forecast IS
 'Promotion-aware model forecast per store x SKU x day for history and the planning horizon to 2027-01-31, with estimated lost units and revenue on stockout days (before substitution). Source: {MODEL_NAME} v{version}.'""")

# Lost revenue by quarter (gross, before substitution)
display(spark.sql(f"""
  SELECT c.fiscal_quarter, f.on_promo, ROUND(SUM(f.lost_revenue_est)) AS lost_revenue_gross,
         ROUND(SUM(f.lost_revenue_est) * 0.6) AS lost_revenue_net_of_40pct_substitution
  FROM {CATALOG}.gold.promo_aware_forecast f JOIN {CATALOG}.silver.dim_calendar c ON f.date = c.date
  WHERE f.is_history GROUP BY ALL ORDER BY 1, 2"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6 · Upcoming promotions: forecast vs. legacy plan
# MAGIC Legacy plan rate = each store x SKU's average legacy forecast on promo days over the last 90 days of history
# MAGIC (how RetailX plans today). Used by the alert view and the what-if app.

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TABLE {CATALOG}.gold.planned_promo_forecast
COMMENT 'Planned and active promotions per store: promotion-aware forecast vs. legacy-style plan, from the champion model.'
AS
WITH legacy_rate AS (
  SELECT store_id, sku_id, AVG(legacy_forecast_units) AS legacy_promo_units_per_day
  FROM {CATALOG}.silver.store_sku_daily
  WHERE on_promo AND date > DATE'{HISTORY_END}' - INTERVAL 90 DAYS
  GROUP BY ALL
)
SELECT ps.promo_id, ps.store_id, ps.region, ps.sku_id, p.sku_name, p.category, ps.promo_type,
       ps.discount_pct, ps.display_flag, ps.feature_ad_flag, ps.start_date, ps.end_date, ps.status,
       COUNT(f.date)                         AS forecast_days,
       SUM(f.forecast_units)                 AS forecast_units,
       COUNT(f.date) * lr.legacy_promo_units_per_day AS legacy_plan_units,
       SUM(f.forecast_units) * MAX(ps.promo_price)  AS forecast_revenue
FROM {CATALOG}.silver.promo_store ps
JOIN {CATALOG}.silver.dim_product p ON ps.sku_id = p.sku_id
JOIN {CATALOG}.gold.promo_aware_forecast f
  ON f.store_id = ps.store_id AND f.sku_id = ps.sku_id AND f.date BETWEEN ps.start_date AND ps.end_date AND NOT f.is_history
LEFT JOIN legacy_rate lr ON lr.store_id = ps.store_id AND lr.sku_id = ps.sku_id
WHERE ps.status IN ('Planned', 'Active')
GROUP BY ps.promo_id, ps.store_id, ps.region, ps.sku_id, p.sku_name, p.category, ps.promo_type, ps.discount_pct,
         ps.display_flag, ps.feature_ad_flag, ps.start_date, ps.end_date, ps.status, lr.legacy_promo_units_per_day
""")
display(spark.sql(f"SELECT category, COUNT(DISTINCT promo_id) AS promos, ROUND(SUM(forecast_units)) AS forecast_units, ROUND(SUM(legacy_plan_units)) AS legacy_plan_units FROM {CATALOG}.gold.planned_promo_forecast GROUP BY ALL"))