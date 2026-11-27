-- =============================================================================
-- 08b · Unity Catalog grants for the What-If app's service principal
-- The app reads silver/gold tables through the SQL warehouse, and Genie runs its
-- queries as the app, so the service principal needs read access to the data.
--
-- Replace <app-service-principal> with the app's service principal application ID
-- (Compute > Apps > your app > Authorization). Keep the backticks.
-- =============================================================================

GRANT USE CATALOG ON CATALOG testretail TO `<app-service-principal>`;
GRANT USE SCHEMA  ON SCHEMA  testretail.silver TO `<app-service-principal>`;
GRANT USE SCHEMA  ON SCHEMA  testretail.gold   TO `<app-service-principal>`;
GRANT SELECT      ON SCHEMA  testretail.silver TO `<app-service-principal>`;
GRANT SELECT      ON SCHEMA  testretail.gold   TO `<app-service-principal>`;

-- Optional: let meeting attendees query the data directly in Genie / SQL
-- (not needed for the published dashboard, which uses embedded credentials).
-- GRANT USE CATALOG ON CATALOG testretail TO `retailx-demo-viewers`;
-- GRANT USE SCHEMA, SELECT ON SCHEMA testretail.gold   TO `retailx-demo-viewers`;
-- GRANT USE SCHEMA, SELECT ON SCHEMA testretail.silver TO `retailx-demo-viewers`;
