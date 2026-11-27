"""
RetailX synthetic data generator (Databricks promo-forecasting demo)

Generates ~2 years of daily store x SKU data for a pilot scope
(25 stores, 40 SKUs, 3 categories) calibrated to the RetailX scenario:
  - Promotions ~60% of target revenue
  - Promo on-shelf availability (OSA) ~90% in 2025, falling to ~80% in Q1-Q3 2026
  - ~70% of promo out-of-stocks caused by under-forecasting
  - Legacy forecast WMAPE > 20% on promo days, negative bias
  - Market demand and regular prices roughly flat (ruled out as drivers)

Root-cause mechanics built into the data:
  1. Demand and regular/promo pricing are stable across the whole history
     (so market demand and pricing are ruled out as drivers).
  2. After holiday-2025 overstock, RetailX launched an "inventory reduction"
     initiative in Jan 2026: planners cut the legacy promo lift assumptions
     and safety stock. Promo availability fell, and revenue with it.
  3. The legacy forecast uses a fixed category lift and ignores discount
     depth, display, feature ads, weather and holidays.
  4. The legacy baseline learns from censored sales (stockout days look like
     low demand), creating a feedback loop.
Non-forecast causes: supplier short-shipments and store execution
(product in backroom, shelf empty).

Usage:
    python generate_retailx_data.py --out ./output [--seed 42]
Outputs CSV files; see README.md for loading into Databricks.
"""
import argparse
import os
import numpy as np
import pandas as pd

# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------
HIST_START = pd.Timestamp("2024-11-04")   # first output day (Monday)
WARMUP_DAYS = 182                         # simulated, not written out
HIST_END = pd.Timestamp("2026-11-15")     # last day of actuals (Sunday)
FUTURE_END = pd.Timestamp("2027-01-31")   # promo calendar / weather horizon
PROGRAM_CHANGE = pd.Timestamp("2026-01-01")  # inventory-reduction initiative
DEMAND_SCALE = 0.69

# Tunable calibration knobs
PROMO_WEEK_PROB = 0.85          # chance an eligible SKU-week starts a promo
PRE_DISC_MEAN, POST_DISC_MEAN = 0.22, 0.22
PRE_DISPLAY_P, POST_DISPLAY_P = 0.30, 0.30
PRE_FEATURE_P, POST_FEATURE_P = 0.40, 0.40
LEGACY_LIFT_MULT = 1.85          # pre-2026
LEGACY_LIFT_MULT_POST = 1.55     # after inventory-reduction initiative
SS_FACTOR_POST = 1.2             # after inventory-reduction initiative
#        # scales legacy per-category lift assumptions
SS_FACTOR = 1.5                # safety-stock multiplier
SHORT_SHIP_SCALE = 0.9         # fraction of (1 - fill rate) that becomes a short shipment
PLANNER_NOISE_SD = 0.18          # per-promo planner override error
STORE_EXEC_P = 0.012            # daily chance of shelf-empty-with-stock event (x2 on promo)

REGIONS = {
    "North":   dict(t_mean=48, t_amp=24),
    "South":   dict(t_mean=70, t_amp=14),
    "East":    dict(t_mean=55, t_amp=20),
    "West":    dict(t_mean=62, t_amp=12),
    "Central": dict(t_mean=52, t_amp=26),
}
CITIES = {
    "North":   [("Minneapolis", "MN"), ("Fargo", "ND"), ("Duluth", "MN"), ("Madison", "WI"), ("Green Bay", "WI")],
    "South":   [("Houston", "TX"), ("Atlanta", "GA"), ("Tampa", "FL"), ("Birmingham", "AL"), ("New Orleans", "LA")],
    "East":    [("Philadelphia", "PA"), ("Richmond", "VA"), ("Hartford", "CT"), ("Albany", "NY"), ("Baltimore", "MD")],
    "West":    [("Phoenix", "AZ"), ("Sacramento", "CA"), ("Las Vegas", "NV"), ("San Diego", "CA"), ("Tucson", "AZ")],
    "Central": [("Chicago", "IL"), ("Kansas City", "MO"), ("Omaha", "NE"), ("Des Moines", "IA"), ("St. Louis", "MO")],
}
FORMATS = {"Supercenter": 1.45, "Neighborhood": 1.0, "Express": 0.6}

CATEGORIES = {
    # name: (subcategories, n_skus, price range, base units/day range,
    #        promo elasticity beta, legacy lift assumption, post-promo dip)
    "Beverages": (["Soft Drinks", "Sparkling Water", "Energy Drinks"], 14, (2.5, 7.5), (8, 22), 3.6, 1.65, 0.92),
    "Snacks":    (["Chips", "Crackers", "Cookies"],                   14, (3.0, 6.0), (6, 16), 3.4, 1.60, 0.85),
    "Household": (["Laundry", "Paper Goods"],                         12, (6.0, 16.0), (2, 7), 3.0, 1.50, 0.78),
}
BRANDS = {
    "Soft Drinks": ["Fizzo", "Cola Royale", "Citrus Pop"],
    "Sparkling Water": ["Aqua Spark", "ClearBubble"],
    "Energy Drinks": ["VoltUp", "Kinetix"],
    "Chips": ["Crunchwell", "Golden Crisp"],
    "Crackers": ["Bakehouse", "Snapwheat"],
    "Cookies": ["Granny's Best", "ChocoLuxe"],
    "Laundry": ["FreshFold", "PureSuds"],
    "Paper Goods": ["SoftLeaf", "EverRoll"],
}
SUPPLIERS = [
    ("SUP01", "Summit Beverage Co.", 3, 0.95),
    ("SUP02", "BlueRiver Bottling", 4, 0.90),
    ("SUP03", "Harvest Snacks Inc.", 3, 0.94),
    ("SUP04", "Crispline Foods", 4, 0.89),
    ("SUP05", "HomeCare Brands LLC", 5, 0.93),
    ("SUP06", "Northfield Paper", 5, 0.90),
]
CAT_SUPPLIERS = {"Beverages": ["SUP01", "SUP02"], "Snacks": ["SUP03", "SUP04"], "Household": ["SUP05", "SUP06"]}

DOW = np.array([0.88, 0.86, 0.90, 0.96, 1.10, 1.28, 1.02])  # Mon..Sun
DOW = DOW / DOW.mean()

HOLIDAYS = {
    # date: (name, {category: multiplier})
    "2024-11-28": ("Thanksgiving", {"Beverages": 1.5, "Snacks": 1.7, "Household": 1.2}),
    "2024-11-27": ("Thanksgiving Eve", {"Beverages": 1.6, "Snacks": 1.8, "Household": 1.2}),
    "2024-12-24": ("Christmas Eve", {"Beverages": 1.6, "Snacks": 1.7, "Household": 1.1}),
    "2024-12-25": ("Christmas Day", {"Beverages": 0.3, "Snacks": 0.3, "Household": 0.3}),
    "2024-12-31": ("New Year's Eve", {"Beverages": 1.8, "Snacks": 1.5, "Household": 1.0}),
    "2025-02-09": ("Big Game Sunday", {"Beverages": 1.7, "Snacks": 2.0, "Household": 1.0}),
    "2025-05-26": ("Memorial Day", {"Beverages": 1.5, "Snacks": 1.4, "Household": 1.0}),
    "2025-07-04": ("Independence Day", {"Beverages": 1.8, "Snacks": 1.7, "Household": 1.0}),
    "2025-09-01": ("Labor Day", {"Beverages": 1.4, "Snacks": 1.4, "Household": 1.0}),
    "2025-11-26": ("Thanksgiving Eve", {"Beverages": 1.6, "Snacks": 1.8, "Household": 1.2}),
    "2025-11-27": ("Thanksgiving", {"Beverages": 1.5, "Snacks": 1.7, "Household": 1.2}),
    "2025-12-24": ("Christmas Eve", {"Beverages": 1.6, "Snacks": 1.7, "Household": 1.1}),
    "2025-12-25": ("Christmas Day", {"Beverages": 0.3, "Snacks": 0.3, "Household": 0.3}),
    "2025-12-31": ("New Year's Eve", {"Beverages": 1.8, "Snacks": 1.5, "Household": 1.0}),
    "2026-02-08": ("Big Game Sunday", {"Beverages": 1.7, "Snacks": 2.0, "Household": 1.0}),
    "2026-05-25": ("Memorial Day", {"Beverages": 1.5, "Snacks": 1.4, "Household": 1.0}),
    "2026-07-04": ("Independence Day", {"Beverages": 1.8, "Snacks": 1.7, "Household": 1.0}),
    "2026-09-07": ("Labor Day", {"Beverages": 1.4, "Snacks": 1.4, "Household": 1.0}),
    "2026-11-25": ("Thanksgiving Eve", {"Beverages": 1.6, "Snacks": 1.8, "Household": 1.2}),
    "2026-11-26": ("Thanksgiving", {"Beverages": 1.5, "Snacks": 1.7, "Household": 1.2}),
    "2026-12-24": ("Christmas Eve", {"Beverages": 1.6, "Snacks": 1.7, "Household": 1.1}),
    "2026-12-25": ("Christmas Day", {"Beverages": 0.3, "Snacks": 0.3, "Household": 0.3}),
    "2026-12-31": ("New Year's Eve", {"Beverages": 1.8, "Snacks": 1.5, "Household": 1.0}),
    "2027-01-31": ("Big Game Sunday", {"Beverages": 1.7, "Snacks": 2.0, "Household": 1.0}),
}


def season_mult(cat, doy):
    if cat == "Beverages":   # summer peak
        return 1 + 0.28 * np.sin(2 * np.pi * (doy - 105) / 365.25)
    if cat == "Snacks":      # mild winter-holiday / summer bumps
        return 1 + 0.08 * np.cos(2 * np.pi * (doy - 355) / 365.25) + 0.06 * np.sin(2 * np.pi * (doy - 120) / 182.6)
    return 1 + 0.04 * np.cos(2 * np.pi * (doy - 15) / 365.25)


# ----------------------------------------------------------------------------
# Dimensions
# ----------------------------------------------------------------------------
def build_dims(rng):
    stores = []
    sid = 1
    for region, cities in CITIES.items():
        for city, state in cities:
            fmt = rng.choice(list(FORMATS), p=[0.3, 0.5, 0.2])
            stores.append(dict(
                store_id=f"S{sid:03d}", store_name=f"RetailX {city}", region=region,
                city=city, state=state, store_format=fmt,
                sqft={"Supercenter": 120000, "Neighborhood": 45000, "Express": 15000}[fmt] + int(rng.integers(-5000, 5000)),
                open_date=str(pd.Timestamp("2012-01-01") + pd.Timedelta(days=int(rng.integers(0, 3500))))[:10],
            ))
            sid += 1
    stores = pd.DataFrame(stores)
    store_factor = np.array([FORMATS[f] for f in stores.store_format]) * rng.lognormal(0, 0.15, len(stores))

    products = []
    pid = 1
    for cat, (subcats, n, (pmin, pmax), (umin, umax), beta, _, _) in CATEGORIES.items():
        for k in range(n):
            sub = subcats[k % len(subcats)]
            brand = BRANDS[sub][k % len(BRANDS[sub])]
            size = rng.choice({"Beverages": ["12pk 12oz", "2L", "6pk 16oz", "8pk 12oz"],
                               "Snacks": ["8oz", "10oz", "Family Size 15oz", "Multipack 12ct"],
                               "Household": ["64 loads", "100oz", "12 rolls", "24 rolls"]}[cat])
            price = round(float(np.floor(rng.uniform(pmin, pmax))) + 0.99, 2)
            products.append(dict(
                sku_id=f"P{pid:04d}", sku_name=f"{brand} {sub} {size}", category=cat, subcategory=sub,
                brand=brand, pack_size=size, regular_price=price,
                unit_cost=round(price * float(rng.uniform(0.55, 0.7)), 2),
                case_pack=int(rng.choice([6, 8, 12])),
                supplier_id=rng.choice(CAT_SUPPLIERS[cat]),
                base_units=float(rng.uniform(umin, umax)),
            ))
            pid += 1
    products = pd.DataFrame(products)
    suppliers = pd.DataFrame(SUPPLIERS, columns=["supplier_id", "supplier_name", "lead_time_days", "contract_fill_rate"])
    return stores, store_factor, products, suppliers


def build_calendar(start, end):
    d = pd.date_range(start, end, freq="D")
    cal = pd.DataFrame({"date": d})
    cal["day_of_week"] = d.day_name()
    cal["week_start"] = (d - pd.to_timedelta(d.dayofweek, unit="D"))
    cal["month"] = d.month
    cal["year"] = d.year
    cal["fiscal_quarter"] = d.year.astype(str) + "-Q" + d.quarter.astype(str)
    cal["holiday_name"] = [HOLIDAYS.get(str(x)[:10], ("", None))[0] for x in d]
    cal["is_holiday"] = cal.holiday_name != ""
    return cal


def build_weather(rng, cal):
    rows = []
    doy = cal.date.dt.dayofyear.values
    for region, p in REGIONS.items():
        normal = p["t_mean"] + p["t_amp"] * np.sin(2 * np.pi * (doy - 105) / 365.25)
        noise = np.zeros(len(doy))
        for i in range(1, len(doy)):
            noise[i] = 0.7 * noise[i - 1] + rng.normal(0, 5)
        temp = normal + noise
        precip = rng.random(len(doy)) < (0.25 + 0.1 * (region in ("East", "South")))
        precip_in = np.where(precip, np.round(rng.gamma(1.2, 0.25, len(doy)), 2), 0.0)
        rows.append(pd.DataFrame({"date": cal.date, "region": region,
                                  "avg_temp_f": np.round(temp, 1), "normal_temp_f": np.round(normal, 1),
                                  "precip_in": precip_in}))
    return pd.concat(rows, ignore_index=True)


def build_promos(rng, products, start, end):
    """Promo events at SKU x region (or ALL) level; ~40% of SKU-days promoted."""
    promos = []
    pid = 1
    weeks = pd.date_range(start - pd.Timedelta(days=start.dayofweek), end, freq="7D")
    for _, prod in products.iterrows():
        w = 0
        while w < len(weeks):
            ws = weeks[w]
            post_change = ws >= PROGRAM_CHANGE
            if rng.random() < PROMO_WEEK_PROB:
                dur_weeks = 1 if rng.random() < 0.7 else 2
                if post_change:
                    disc = float(np.clip(rng.normal(POST_DISC_MEAN, 0.06), 0.15, 0.45))
                    display = rng.random() < POST_DISPLAY_P
                    feature = rng.random() < POST_FEATURE_P
                else:
                    disc = float(np.clip(rng.normal(PRE_DISC_MEAN, 0.05), 0.10, 0.35))
                    display = rng.random() < PRE_DISPLAY_P
                    feature = rng.random() < PRE_FEATURE_P
                disc = round(disc * 20) / 20  # 5% steps
                scope = "ALL" if rng.random() < 0.6 else rng.choice(list(REGIONS))
                ptype = "BOGO 50%" if disc >= 0.40 else ("TPR + Endcap" if display else ("TPR + Circular" if feature else "TPR"))
                s = ws
                e = ws + pd.Timedelta(days=7 * dur_weeks - 1)
                promos.append(dict(
                    promo_id=f"PR{pid:05d}", sku_id=prod.sku_id, region_scope=scope,
                    start_date=s, end_date=e, promo_type=ptype, discount_pct=disc,
                    display_flag=bool(display), feature_ad_flag=bool(feature),
                    promo_price=round(prod.regular_price * (1 - disc), 2),
                    status="Completed" if e <= HIST_END else ("Active" if s <= HIST_END else "Planned"),
                ))
                pid += 1
                w += dur_weeks + (1 if rng.random() < 0.7 else 0)
            else:
                w += 1
    return pd.DataFrame(promos)


# ----------------------------------------------------------------------------
# Simulation
# ----------------------------------------------------------------------------
def simulate(rng, stores, store_factor, products, suppliers, promos, weather, sim_start, sim_end):
    dates = pd.date_range(sim_start, sim_end, freq="D")
    D, S, P = len(dates), len(stores), len(products)
    N = S * P
    s_idx = np.repeat(np.arange(S), P)
    p_idx = np.tile(np.arange(P), S)
    cats = products.category.values
    cat_n = cats[p_idx]
    sub_n = products.subcategory.values[p_idx]
    price_n = products.regular_price.values[p_idx]
    region_n = stores.region.values[s_idx]

    sup = suppliers.set_index("supplier_id")
    lead_n = sup.loc[products.supplier_id.values[p_idx], "lead_time_days"].values.astype(int)
    fill_n = sup.loc[products.supplier_id.values[p_idx], "contract_fill_rate"].values
    case_n = products.case_pack.values[p_idx]

    # --- expected base demand ---
    doy = dates.dayofyear.values
    dow = dates.dayofweek.values
    base = (products.base_units.values[p_idx] * store_factor[s_idx] * DEMAND_SCALE)[None, :]
    seas = np.zeros((D, N))
    hol = np.ones((D, N))
    for c in CATEGORIES:
        m = cat_n == c
        seas[:, m] = season_mult(c, doy)[:, None]
        for i, d in enumerate(dates):
            h = HOLIDAYS.get(str(d)[:10])
            if h:
                hol[i, m] = h[1][c]
    trend = (1 + 0.01 * (np.arange(D) / 365.25))[:, None]   # +1%/yr: market flat
    # weather
    wx = weather.pivot(index="date", columns="region", values="avg_temp_f").reindex(dates)
    wn = weather.pivot(index="date", columns="region", values="normal_temp_f").reindex(dates)
    wp = weather.pivot(index="date", columns="region", values="precip_in").reindex(dates)
    temp_dev = (wx[region_n].values - wn[region_n].values)
    wmult = np.ones((D, N))
    bev = cat_n == "Beverages"
    wmult[:, bev] = np.clip(1 + 0.018 * temp_dev[:, bev], 0.7, 1.4)
    wmult *= np.where(wp[region_n].values > 0.3, 0.93, 1.0)

    mu_base = base * DOW[dow][:, None] * seas * hol * trend * wmult

    # --- promotions ---
    disc = np.zeros((D, N))
    disp = np.zeros((D, N), bool)
    feat = np.zeros((D, N), bool)
    promo_idx = np.full((D, N), -1, dtype=np.int32)
    sku_pos = {s: i for i, s in enumerate(products.sku_id)}
    d0 = dates[0]
    for k, pr in enumerate(promos.itertuples()):
        a = (pr.start_date - d0).days
        b = (pr.end_date - d0).days
        if b < 0 or a >= D:
            continue
        a, b = max(a, 0), min(b, D - 1)
        cols = np.where((p_idx == sku_pos[pr.sku_id]) & ((pr.region_scope == "ALL") | (region_n == pr.region_scope)))[0]
        disc[a:b + 1, cols] = pr.discount_pct
        disp[a:b + 1, cols] = pr.display_flag
        feat[a:b + 1, cols] = pr.feature_ad_flag
        promo_idx[a:b + 1, cols] = k
    on_promo = promo_idx >= 0
    beta_n = np.array([CATEGORIES[c][4] for c in cat_n])[None, :]
    lift = np.where(on_promo, np.exp(beta_n * disc) * np.where(disp, 1.35, 1.0) * np.where(feat, 1.15, 1.0), 1.0)

    # post-promo dip (7 days after promo ends, if not on promo)
    dip_n = np.array([CATEGORIES[c][6] for c in cat_n])
    post = np.zeros((D, N), bool)
    ended = on_promo[:-1] & ~on_promo[1:]
    for lag in range(1, 8):
        post[lag:, :] |= ended[: D - lag]
    post &= ~on_promo
    dip = np.where(post, dip_n[None, :], 1.0)

    # cannibalization: non-promo SKUs in same store+subcategory as a promoted SKU
    key = pd.Series(s_idx.astype(str)) + "|" + pd.Series(sub_n)
    codes, uniq = pd.factorize(key)
    grp_promo = np.zeros((D, len(uniq)), bool)
    for g in range(len(uniq)):
        grp_promo[:, g] = on_promo[:, codes == g].any(axis=1)
    cann = np.where(grp_promo[:, codes] & ~on_promo, 0.90, 1.0)

    mu = mu_base * lift * dip * cann
    demand = rng.poisson(mu * rng.gamma(10, 1 / 10, size=(D, N)))   # neg-binomial noise

    # --- legacy forecast + inventory simulation ---
    legacy_lift_n = np.array([CATEGORIES[c][5] for c in cat_n]) * LEGACY_LIFT_MULT
    level = mu_base[:28].mean(axis=0) / 1.0  # initial level (per avg dow)
    level = np.maximum(level, 0.5)
    alpha = 0.08
    Lmax = lead_n.max() + 2
    pipeline = np.zeros((Lmax + 1, N))       # arrivals by days-ahead
    on_order_qty = np.zeros(N)

    post_flag = dates >= PROGRAM_CHANGE
    # planner judgment error per promo event (applied to the legacy lift)
    promo_noise = np.append(rng.lognormal(0, PLANNER_NOISE_SD, len(promos)), 1.0)
    lift_adj = LEGACY_LIFT_MULT_POST / LEGACY_LIFT_MULT

    def legacy_fc(t, lvl, plan_t=None):
        """legacy forecast for day t using level lvl; ignores discount/display/weather/holidays.
        plan_t: day on which the plan is made (sets which lift assumption applies)."""
        pt = t if plan_t is None else plan_t
        ll = legacy_lift_n * (lift_adj if post_flag[pt] else 1.0)
        return lvl * DOW[dow[t]] * np.where(on_promo[t], ll * promo_noise[promo_idx[t]], 1.0)

    # init on-hand
    on_hand = np.ceil(level * (lead_n + 3))
    short_recent = np.zeros(N, int)  # days since a short shipment arrived (big=none)
    short_recent[:] = 99

    out = {k: np.zeros((D, N), dtype=np.float32) for k in
           ["sold", "oh_open", "receipts", "oh_close", "on_order", "fc"]}
    oos = np.zeros((D, N), bool)
    cause = np.zeros((D, N), np.int8)   # 0 none, 1 under_forecast, 2 supplier_shortfall, 3 store_execution
    level_hist = np.zeros((D, N))

    exec_p = np.full(N, STORE_EXEC_P)
    for t in range(D):
        level_hist[t] = level
        # receipts arrive at start of day
        rec = pipeline[0].copy()
        pipeline[:-1] = pipeline[1:]
        pipeline[-1] = 0
        on_order_qty -= rec
        short_recent += 1
        oh_open = on_hand.copy()
        avail = on_hand + rec

        # store execution failure (shelf empty though stock in building)
        pexec = exec_p * np.where(on_promo[t], 2.0, 1.0)
        exec_fail = rng.random(N) < pexec
        dem = demand[t].astype(float)
        sellable = np.where(exec_fail, np.floor(avail * 0.0), avail)
        sold = np.where(exec_fail, np.minimum(np.floor(dem * rng.uniform(0.2, 0.6, N)), avail), np.minimum(dem, sellable))
        is_oos = (dem > sold) & ((sold >= avail) | exec_fail)
        on_hand = avail - sold

        c = np.zeros(N, np.int8)
        c[is_oos] = 1
        c[is_oos & (short_recent >= 0) & (short_recent <= 3)] = 2
        c[is_oos & exec_fail] = 3
        oos[t] = is_oos
        cause[t] = c

        # legacy level update: learns from observed (censored) non-promo, non-holiday sales
        upd = ~on_promo[t] & (hol[t] == 1.0)
        obs = sold / DOW[dow[t]]
        level = np.where(upd, (1 - alpha) * level + alpha * obs, level)
        level = np.maximum(level, 0.3)

        # fixed-lag legacy forecast record (made 3 days earlier)
        lagged = level_hist[max(t - 3, 0)]
        out["fc"][t] = legacy_fc(t, lagged, max(t - 3, 0))

        # ordering: order-up-to over lead time + 1 review day, using legacy forecast
        horizon_fc = np.zeros(N)
        for h in range(1, Lmax + 2):
            th = min(t + h, D - 1)
            within = h <= lead_n + 1
            horizon_fc += np.where(within, legacy_fc(th, level, t), 0.0)
        ss = (SS_FACTOR_POST if post_flag[t] else SS_FACTOR) * 0.45 * level * np.sqrt(lead_n + 1)
        target = horizon_fc + ss
        need = np.maximum(target - on_hand - on_order_qty, 0)
        qty = np.ceil(need / case_n) * case_n
        # supplier fill
        shorted = (qty > 0) & (rng.random(N) < (1 - fill_n) * SHORT_SHIP_SCALE)
        ship = np.where(shorted, np.floor(qty * rng.uniform(0.4, 0.8, N)), qty)
        # schedule arrival at lead time
        for L in np.unique(lead_n):
            m = lead_n == L
            pipeline[L - 1, m] += ship[m]
        on_order_qty += ship
        # remember short shipment arrival window
        short_recent = np.where(shorted, -lead_n, short_recent)

        out["sold"][t] = sold
        out["oh_open"][t] = oh_open
        out["receipts"][t] = rec
        out["oh_close"][t] = on_hand
        out["on_order"][t] = on_order_qty

    return dict(dates=dates, s_idx=s_idx, p_idx=p_idx, demand=demand, mu=mu, mu_base=mu_base,
                disc=disc, on_promo=on_promo, promo_idx=promo_idx, price_n=price_n,
                oos=oos, cause=cause, **out)


# ----------------------------------------------------------------------------
# Output tables
# ----------------------------------------------------------------------------
def to_tables(sim, stores, products, promos, cal, out_start):
    dates = sim["dates"]
    keep = dates >= out_start
    D = keep.sum()
    N = len(sim["s_idx"])
    dts = np.repeat(dates[keep].values, N)
    store_ids = np.tile(stores.store_id.values[sim["s_idx"]], D)
    sku_ids = np.tile(products.sku_id.values[sim["p_idx"]], D)
    pidx = sim["promo_idx"][keep].ravel()
    promo_ids = np.where(pidx >= 0, promos.promo_id.values[np.maximum(pidx, 0)], "")
    reg_price = np.tile(sim["price_n"], D)
    disc = sim["disc"][keep].ravel()
    sell_price = np.round(reg_price * (1 - disc), 2)
    sold = sim["sold"][keep].ravel().astype(int)

    sales = pd.DataFrame({
        "date": dts, "store_id": store_ids, "sku_id": sku_ids,
        "units_sold": sold, "regular_price": reg_price, "selling_price": sell_price,
        "net_revenue": np.round(sold * sell_price, 2),
        "on_promo": pidx >= 0, "promo_id": promo_ids,
    })
    cause_map = np.array(["", "under_forecast", "supplier_shortfall", "store_execution"])
    inventory = pd.DataFrame({
        "date": dts, "store_id": store_ids, "sku_id": sku_ids,
        "on_hand_open": sim["oh_open"][keep].ravel().astype(int),
        "receipts": sim["receipts"][keep].ravel().astype(int),
        "on_hand_close": sim["oh_close"][keep].ravel().astype(int),
        "on_order": sim["on_order"][keep].ravel().astype(int),
        "oos_flag": sim["oos"][keep].ravel(),
        "oos_root_cause": cause_map[sim["cause"][keep].ravel()],
    })
    forecast = pd.DataFrame({
        "date": dts, "store_id": store_ids, "sku_id": sku_ids,
        "forecast_units": np.round(sim["fc"][keep].ravel(), 2),
        "forecast_lag_days": 3, "forecast_model": "legacy_ewma_v3",
    })
    truth = pd.DataFrame({
        "date": dts, "store_id": store_ids, "sku_id": sku_ids,
        "true_demand_units": sim["demand"][keep].ravel(),
        "expected_demand_units": np.round(sim["mu"][keep].ravel(), 3),
    })

    # weekly x category revenue targets: plan = 93% of expected demand revenue x growth
    exp_rev = sim["mu"][keep] * (sim["price_n"][None, :] * (1 - sim["disc"][keep]))
    cat_n = products.category.values[sim["p_idx"]]
    wk = pd.Series(dates[keep]).dt.to_period("W-SUN").dt.start_time.values
    rows = []
    onp = sim["on_promo"][keep]
    for c in CATEGORIES:
        m = cat_n == c
        promo_rev = (exp_rev[:, m] * onp[:, m]).sum(axis=1)
        non_rev = (exp_rev[:, m] * ~onp[:, m]).sum(axis=1)
        df = pd.DataFrame({"week_start": wk, "promo": promo_rev, "non": non_rev}).groupby("week_start").sum()
        for w, r in df.iterrows():
            g = 1.04 if w >= PROGRAM_CHANGE else 1.02   # 2026 plan assumed +4% growth
            rows.append(dict(week_start=w, category=c,
                             target_promo_revenue=round(r.promo * 0.93 * g, 2),
                             target_nonpromo_revenue=round(r.non * 0.93 * g, 2)))
    targets = pd.DataFrame(rows)
    targets["target_total_revenue"] = (targets.target_promo_revenue + targets.target_nonpromo_revenue).round(2)
    targets = targets[targets.week_start <= HIST_END]
    return sales, inventory, forecast, truth, targets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="./output")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(os.path.join(args.out, "_validation_only"), exist_ok=True)

    sim_start = HIST_START - pd.Timedelta(days=WARMUP_DAYS)
    stores, store_factor, products, suppliers = build_dims(rng)
    cal = build_calendar(sim_start, FUTURE_END)
    weather = build_weather(rng, cal)
    promos = build_promos(rng, products, sim_start, FUTURE_END)
    sim = simulate(rng, stores, store_factor, products, suppliers, promos, weather, sim_start, HIST_END)
    sales, inventory, forecast, truth, targets = to_tables(sim, stores, products, promos, cal, HIST_START)

    cal = cal[cal.date >= HIST_START]
    weather = weather[weather.date >= HIST_START]
    promos = promos[promos.end_date >= HIST_START]

    w = lambda df, name: df.to_csv(os.path.join(args.out, name), index=False, date_format="%Y-%m-%d")
    w(stores, "dim_store.csv")
    w(products.drop(columns=["base_units"]), "dim_product.csv")
    w(suppliers, "dim_supplier.csv")
    w(cal, "dim_calendar.csv")
    w(weather, "fact_weather.csv")
    w(promos, "promo_calendar.csv")
    w(sales, "fact_sales_daily.csv")
    w(inventory, "fact_inventory_daily.csv")
    w(forecast, "fact_legacy_forecast_daily.csv")
    w(targets, "revenue_targets_weekly.csv")
    w(truth, os.path.join("_validation_only", "synthetic_true_demand.csv"))
    print("done:", args.out)


if __name__ == "__main__":
    main()
