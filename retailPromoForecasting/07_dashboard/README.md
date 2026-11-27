# 07 · AI/BI dashboard: "RetailX Executive Control Tower"

Four pages plus global Region / Category filters:

| Page | What it shows | Source tables |
|---|---|---|
| **Revenue vs Target** | Quarterly KPIs (attainment, promo share of target, promo vs non-promo OSA), weekly actual vs target | `gold.revenue_vs_target_weekly`, `gold.promo_kpis_daily` |
| **On-Shelf Availability** | Weekly promo vs non-promo OSA (watch the Jan 2026 drop), stockout root causes, OSA heatmap by region x category, recoverable revenue at 93% OSA | `gold.promo_kpis_daily`, `gold.oos_root_cause_daily`, `gold.promo_aware_forecast` |
| **Forecast Accuracy** | Legacy vs promotion-aware WMAPE and bias; promo weeks actual vs both forecasts | `gold.forecast_backtest_summary`, `gold.forecast_backtest_weekly` |
| **Promo Planning & Risk** | Upcoming promos: forecast vs supply with risk level; lowest-availability promos in 2026-Q3; link to the Genie space | `gold.v_oos_risk_upcoming`, `gold.promo_performance` |

## Option A · Deploy with the notebook (recommended)

Run `07_deploy_dashboard.py` from the repo's Git folder. Set the `genie_space_id` widget (step 06). The notebook fills in the logo URL and Genie link, creates or updates the dashboard, and publishes it with embedded credentials. Then follow the last cell to link the Genie space to the **Ask Genie** button.

## Option B · Import by hand

1. Open `RetailX_Executive_Control_Tower.lvdash.json` in a text editor and replace:
   - `__GENIE_SPACE_ID__` → your Genie space ID
   - `__LOGO_URL__` → a URL to the logo. Easiest: open `08_whatif_app/assets/retailx_logo.png` in the workspace, or use
     `https://<workspace-host>/ajax-api/2.0/workspace/export?path=<url-encoded workspace path to retailx_logo.png>&direct_download=true&format=AUTO&o=<workspace-id>`.
     You can also delete the logo widget and add an image widget in the editor.
2. **Dashboards → Create dashboard ▾ → Import dashboard from file** and pick the edited file.
3. Choose a SQL warehouse, check the pages render, then **Publish** → *Embed credentials* → **Enable Genie** → **Link existing Genie space**.

## Notes

- The dashboard reads from `testretail.*`. If you changed the catalog, Option A handles it (`catalog` widget); for Option B, find-and-replace `testretail.` in the JSON.
- Publishing with **embedded credentials** lets viewers see data without their own table grants. Viewers still need read access to the logo file for it to show.
- Re-run the notebook after you change the JSON; it updates the existing dashboard in place.
