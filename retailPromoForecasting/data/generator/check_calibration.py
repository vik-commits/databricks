import sys, pandas as pd, numpy as np
d = sys.argv[1]
s = pd.read_csv(f"{d}/fact_sales_daily.csv", parse_dates=["date"])
inv = pd.read_csv(f"{d}/fact_inventory_daily.csv", usecols=["oos_flag","oos_root_cause"])
fc = pd.read_csv(f"{d}/fact_legacy_forecast_daily.csv", usecols=["forecast_units"])
tr = pd.read_csv(f"{d}/_validation_only/synthetic_true_demand.csv", usecols=["true_demand_units"])
tg = pd.read_csv(f"{d}/revenue_targets_weekly.csv", parse_dates=["week_start"])
s["oos"]=inv.oos_flag.values; s["cause"]=inv.oos_root_cause.values
s["fc"]=fc.forecast_units.values; s["dem"]=tr.true_demand_units.values
s["q"]=s.date.dt.year.astype(str)+"-Q"+s.date.dt.quarter.astype(str)
g=s.groupby(["q","on_promo"])
r=pd.DataFrame({"OSA":1-g.oos.mean(),
  "WMAPE_vs_sales":g.apply(lambda x:(x.fc-x.units_sold).abs().sum()/x.units_sold.sum()),
  "bias_vs_sales":g.apply(lambda x:(x.fc-x.units_sold).sum()/x.units_sold.sum()),
  "bias_vs_demand":g.apply(lambda x:(x.fc-x.dem).sum()/x.dem.sum()),
  "rev":g.net_revenue.sum()})
print(r.round(3).unstack().to_string())
po=s[s.on_promo & s.oos & (s.date>="2026-01-01")&(s.date<"2026-10-01")]
print("\nPromo OOS cause share Q1-Q3 2026:\n",po.cause.value_counts(normalize=True).round(3))
po=s[s.on_promo & s.oos & (s.date<"2026-01-01")]
print("Promo OOS cause share pre-2026:\n",po.cause.value_counts(normalize=True).round(3))
tg["q"]=tg.week_start.dt.year.astype(str)+"-Q"+tg.week_start.dt.quarter.astype(str)
tq=tg.groupby("q")[["target_promo_revenue","target_total_revenue"]].sum()
aq=s.groupby("q").net_revenue.sum()
tq["actual"]=aq; tq["attain"]=tq.actual/tq.target_total_revenue; tq["promo_share_target"]=tq.target_promo_revenue/tq.target_total_revenue
print("\n",tq.round(3).to_string())
# recoverable estimate: promo demand revenue x (0.93-OSA) x (1-0.4 substitution)
m=(s.date>="2026-01-01")&(s.date<"2026-10-01")&s.on_promo
pdrev=(s[m].dem*s[m].selling_price).sum()/3
osa=1-s[m].oos.mean()
print(f"\npromo demand rev/qtr {pdrev:,.0f}; OSA {osa:.3f}; recoverable/qtr at 93% OSA, 40% substitution: {pdrev*(0.93-osa)*0.6:,.0f}")
print("rows",len(s))
# weekly store x SKU level forecast accuracy (typical reporting grain)
s["wk"]=s.date.dt.to_period("W-SUN")
w=s.groupby(["wk","store_id","sku_id"]).agg(fc=("fc","sum"),sold=("units_sold","sum"),promo=("on_promo","max")).reset_index()
w["yr26"]=w.wk.dt.start_time>="2026-01-01"
for (p,y),x in w.groupby(["promo","yr26"]):
    print(f"weekly promo={p} 2026={y}: WMAPE {(x.fc-x.sold).abs().sum()/x.sold.sum():.3f} bias {(x.fc-x.sold).sum()/x.sold.sum():.3f}")
