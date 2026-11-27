# 08 · Databricks App: "What-If Promo Planner"

A Streamlit app with two tabs:

1. **What-if planner**: pick a planned promotion (most under-planned first), set up Scenario A and Scenario B next to the promotion *as scheduled* (discount, endcap display, circular/digital ad, 7 or 14 days, stock build over the legacy plan), and compare demand, supply, projected OSA, revenue, margin and lost revenue, store by store. Forecasts come live from the Model Serving endpoint (step 04). **Execute** is a placeholder for a replenishment / ordering integration and sends nothing.
2. **Ask RetailX Promo Analyst**: a chat with the Genie space from step 06, through the Genie Conversation API. Each answer shows its table and the SQL Genie ran.

## Files

| File | Purpose |
|---|---|
| `app.py` | The app |
| `app.yaml` | Start command and environment variables (bound to app resources) |
| `requirements.txt` | Python dependencies |
| `assets/` | RetailX logo and icon |
| `08b_grant_app_permissions.sql` | Unity Catalog grants for the app's service principal |

## App resources (must match `app.yaml`)

| Resource type | Resource | Key | Permission | Env var |
|---|---|---|---|---|
| SQL warehouse | your serverless warehouse | `sql-warehouse` | Can use | `DATABRICKS_WAREHOUSE_ID` |
| Serving endpoint | `retailx-promo-forecast` (step 04) | `serving-endpoint` | Can query | `SERVING_ENDPOINT` |
| Genie space | `RetailX Promo Analyst` (step 06) | `genie-space` | Can run | `GENIE_SPACE_ID` |

`CATALOG` is set directly in `app.yaml` (`testretail`). Change it there if you use another catalog.

## Deploy (UI)

1. **Compute → Apps → Create app → Create a custom app**. Name: `retailx-whatif-planner`.
2. In **App resources**, add the three resources in the table above, with exactly those keys.
3. Create the app. Then open it → **Deploy** → choose the source folder: `<repo>/08_whatif_app` in your workspace Git folder.
4. Copy the app's **service principal** name or application ID (app **Authorization** tab), put it in `08b_grant_app_permissions.sql`, and run that file in the SQL editor.
5. Open the app URL. The first forecast after the endpoint has scaled to zero can take a minute or two; the app retries.

## Deploy (CLI, alternative)

```bash
databricks sync ./08_whatif_app /Workspace/Users/<you>/retailx-whatif-planner
databricks apps deploy retailx-whatif-planner \
  --source-code-path /Workspace/Users/<you>/retailx-whatif-planner
```
Create the app and add its resources in the UI first (steps 1–2), or with `databricks apps create`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "DATABRICKS_WAREHOUSE_ID is empty" | Add the warehouse resource with key `sql-warehouse`, then redeploy |
| "The app can't see SQL warehouse" / permission errors on tables | Run `08b_grant_app_permissions.sql` for the app's service principal |
| "No planned promotions found" | Steps 02 and 03 haven't run, or `CATALOG` in `app.yaml` is wrong |
| Forecast endpoint "waking up" | Scale-to-zero cold start. Send a warm-up request 10 minutes before the meeting (step 04, last cell) |
| "GENIE_SPACE_ID is empty" / Genie errors | Add the Genie space resource (`genie-space`, Can run); the service principal also needs SELECT on the tables (grants file) |
