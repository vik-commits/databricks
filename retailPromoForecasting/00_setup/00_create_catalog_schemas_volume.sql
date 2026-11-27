-- =============================================================================
-- 00 · Unity Catalog setup for the RetailX promo-forecasting demo
-- Run in the SQL editor (any SQL warehouse) or a notebook with %sql.
--
-- Creates:  catalog  testretail
--           schemas  raw, bronze, silver, gold, ml, validation
--           volume   testretail.raw.landing   (upload the CSVs from data/raw here)
--
-- Using a different catalog name? Replace "testretail" in every file of this repo
-- (see README > "Using a different catalog").
-- If you can't create catalogs, ask an admin to create one and grant you
-- USE CATALOG + CREATE SCHEMA on it, then skip the CREATE CATALOG line.
-- =============================================================================

CREATE CATALOG IF NOT EXISTS testretail
  COMMENT 'RetailX promo-forecasting demo (synthetic data).';

CREATE SCHEMA IF NOT EXISTS testretail.raw        COMMENT 'Landing zone for raw CSV files.';
CREATE SCHEMA IF NOT EXISTS testretail.bronze     COMMENT 'Raw CSVs loaded as Delta tables (step 01).';
CREATE SCHEMA IF NOT EXISTS testretail.silver     COMMENT 'Typed, cleaned and conformed tables (Lakeflow pipeline, step 02).';
CREATE SCHEMA IF NOT EXISTS testretail.gold       COMMENT 'Business-ready tables for the dashboard, Genie, alerts and the app.';
CREATE SCHEMA IF NOT EXISTS testretail.ml         COMMENT 'Registered forecasting models (step 03).';
CREATE SCHEMA IF NOT EXISTS testretail.validation COMMENT 'Simulation ground truth. Evaluation only: never for training, dashboards or Genie.';

CREATE VOLUME IF NOT EXISTS testretail.raw.landing
  COMMENT 'Upload data/raw/*.csv here; put synthetic_true_demand.csv in the _validation_only/ subfolder.';

-- Next: upload the files (README, step 00), then run 01_ingest_bronze.py.
