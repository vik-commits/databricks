# 05 · OOS-risk view and alert

`05_create_oos_risk_view.sql` creates `testretail.gold.v_oos_risk_upcoming`. The dashboard's **Promo Planning & Risk** page and the Genie space read from it, so run this step **before** importing the dashboard (step 07).

## Run it

Open `05_create_oos_risk_view.sql` in the **SQL editor**, pick a SQL warehouse, and **Run all**. The sanity-check query at the end shows the rows by risk level.

## Create the alert (optional but good for the demo)

The alert shows the "proactive" part of the story: planners hear about a promo that is about to stock out *before* it happens.

1. In the SQL editor, copy the **ALERT QUERY** block (bottom of the file) into a new query. Save it as `RetailX · High OOS risk, next 14 days`.
2. **Alerts → Create alert** (or **Schedule → Add alert** from the saved query).
3. Condition: `high_risk_promo_stores` **>** `0`. Evaluate on the **first row**.
4. Schedule: daily, for example at 06:00 local time.
5. Notifications: add yourself (email) or a Slack / Teams destination your admin has set up.
6. Optional custom body: `{{high_risk_promos}} promotions ({{high_risk_promo_stores}} store-SKUs) start within 14 days with ~{{shortfall_units}} units short; ~${{revenue_at_risk_usd}} revenue at risk. Open the What-If Promo Planner to fix them.`

> The synthetic history ends on **2026-11-15**. `days_to_start` counts from that as-of date, not from today, so the alert keeps firing the same way whenever you demo it.

## Tuning

The thresholds (80% / 97%) and the 14-day window are in the SQL. 97% matches the best-in-class on-shelf availability benchmark used throughout the demo.
