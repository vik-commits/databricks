"""RetailX What-If Promo Planner v3: scenario comparison + chat with the RetailX Promo Analyst Genie agent.

Pick a planned promotion, set up two scenarios next to the promotion as scheduled, and compare
demand, supply, projected on-shelf availability, revenue and margin. "Execute" is a placeholder
for an execution layer (replenishment / ordering system) and sends nothing.

Resources (app.yaml): sql-warehouse -> DATABRICKS_WAREHOUSE_ID, serving-endpoint -> SERVING_ENDPOINT,
genie-space -> GENIE_SPACE_ID (Can run).
"""
import os
import time
from pathlib import Path
import numpy as np
import pandas as pd
import streamlit as st
from databricks import sql
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config

CATALOG = os.getenv("CATALOG", "testretail")
WAREHOUSE_ID = os.getenv("DATABRICKS_WAREHOUSE_ID")
ENDPOINT = os.getenv("SERVING_ENDPOINT", "retailx-promo-forecast")
GENIE_SPACE_ID = os.getenv("GENIE_SPACE_ID")  # injected from the app resource "genie-space" (app.yaml)
GENIE_NAME = "RetailX Promo Analyst"
TARGET_OSA = 0.97
AS_OF = "2026-11-15"

ASSETS = Path(__file__).parent / "assets"
LOGO, ICON = ASSETS / "retailx_logo.png", ASSETS / "retailx_icon.png"
st.set_page_config(page_title="RetailX Ops Control Tower", page_icon=str(ICON) if ICON.exists() else None, layout="wide")
cfg = Config()


# ---------------- Connections ----------------
@st.cache_resource
def ws():
    # Default SDK read timeout is 60s; a serving endpoint waking from scale-to-zero can take longer.
    return WorkspaceClient(config=Config(http_timeout_seconds=300))


@st.cache_resource
def sql_conn():
    # Fail after ~2 minutes instead of retrying silently for up to 15 minutes.
    return sql.connect(server_hostname=cfg.host, http_path=f"/sql/1.0/warehouses/{WAREHOUSE_ID}",
                       credentials_provider=lambda: cfg.authenticate,
                       _retry_stop_after_attempts_duration=120, _socket_timeout=120)


def ensure_warehouse():
    """Show a clear message instead of hanging when the warehouse is missing, not shared, or stopped."""
    if not WAREHOUSE_ID:
        st.error("DATABRICKS_WAREHOUSE_ID is empty. In the app's **Resources**, add your SQL warehouse with the key "
                 "`sql-warehouse` (it must match app.yaml), then redeploy.")
        return False
    try:
        wh = ws().warehouses.get(WAREHOUSE_ID)
    except Exception as e:
        st.error(f"The app can't see SQL warehouse `{WAREHOUSE_ID}`: {e}. Add it as an app resource with *Can use*.")
        return False
    state = wh.state.value if wh.state else "UNKNOWN"
    if state == "RUNNING":
        return True
    with st.status(f"SQL warehouse **{wh.name}** is {state}. Starting it...", expanded=True) as box:
        try:
            ws().warehouses.start(WAREHOUSE_ID)
        except Exception:
            pass  # it also starts on the first query
        for _ in range(60):  # up to 10 minutes
            state = ws().warehouses.get(WAREHOUSE_ID).state.value
            box.write(f"State: {state}")
            if state == "RUNNING":
                box.update(label="SQL warehouse is running", state="complete")
                return True
            time.sleep(10)
    st.error("The SQL warehouse did not start within 10 minutes. Start it from the SQL Warehouses page and reload.")
    return False


@st.cache_data(ttl=600)
def query(q: str) -> pd.DataFrame:
    with sql_conn().cursor() as cur:
        cur.execute(q)
        return cur.fetchall_arrow().to_pandas()


def forecast(records, attempts=4):
    """Score on Model Serving; retry while a scaled-to-zero endpoint wakes up instead of failing on the first timeout."""
    last = None
    for i in range(attempts):
        try:
            resp = ws().serving_endpoints.query(name=ENDPOINT, dataframe_records=records)
            return [p["forecast_units"] for p in resp.predictions]
        except Exception as e:  # ReadTimeout / 503 / 504 while the endpoint cold-starts
            last = e
            msg = str(e).lower()
            if not any(t in msg for t in ("timed out", "timeout", "503", "504", "temporarily", "scale", "not ready")):
                raise
            st.toast(f"Forecast endpoint `{ENDPOINT}` is waking up (attempt {i + 1}/{attempts})…", icon="⏳")
            time.sleep(15)
    raise RuntimeError(f"Forecast endpoint `{ENDPOINT}` didn't respond after {attempts} tries. "
                       f"It may still be scaling up from zero; wait a minute and click Run comparison again. ({last})")


# ---------------- Scenario math ----------------
def score(stores, sku_id, start, s):
    """Daily forecast per store for one scenario (one endpoint call)."""
    dates = pd.date_range(start, periods=s["days"], freq="D")
    rows = [{"store_id": st_id, "sku_id": sku_id, "date": d.strftime("%Y-%m-%d"), "discount_pct": float(s["discount"]),
             "display_flag": bool(s["display"]), "feature_ad_flag": bool(s["feature"]), "promo_day_idx": i + 1,
             "promo_length": int(s["days"]), "temp_dev": 0.0, "precip_in": 0.0, "n_subcat_promos": 0,
             "days_since_promo_end": 99.0}
            for st_id in stores for i, d in enumerate(dates)]
    df = pd.DataFrame(rows)
    df["forecast_units"] = forecast(rows)
    return df


def evaluate(daily, rates, s, regular_price, unit_cost):
    """Per store: demand, supply, projected OSA (share of days before supply runs out), revenue, margin."""
    price = regular_price * (1 - s["discount"])
    out = []
    for store, g in daily.groupby("store_id"):
        supply = float(rates.get(store, 0.0)) * s["days"] * (1 + s["build"] / 100)
        cum = g.forecast_units.cumsum().values
        demand = float(g.forecast_units.sum())
        sold = min(demand, supply)
        out.append({"store_id": store, "demand_units": demand, "supply_units": supply,
                    "projected_osa": int((cum <= supply).sum()) / len(g), "units_sold": sold,
                    "revenue": sold * price, "margin": sold * (price - unit_cost),
                    "lost_revenue": (demand - sold) * price})
    return pd.DataFrame(out)


def kpis(df):
    return {"Demand (units)": df.demand_units.sum(), "Supply (units)": df.supply_units.sum(),
            "Projected OSA": df.projected_osa.mean(), "Revenue": df.revenue.sum(), "Margin": df.margin.sum(),
            "Lost revenue": df.lost_revenue.sum(), "Stores below 97% OSA": int((df.projected_osa < TARGET_OSA).sum())}


MONEY = ("Revenue", "Margin", "Lost revenue")
LOWER_IS_BETTER = ("Lost revenue", "Stores below 97% OSA")


def fmt_value(k, v):
    if k == "Projected OSA":
        return f"{v:.1%}"
    if k in MONEY:
        return f"{'-' if v < 0 else ''}${abs(v):,.0f}"
    return f"{v:,.0f}"


def fmt_delta(k, d):
    if abs(d) < 1e-9:
        return None  # no arrow when nothing changed
    if k == "Projected OSA":
        return f"{d * 100:+.1f} pts"
    if k in MONEY:
        return f"{'-' if d < 0 else '+'}${abs(d):,.0f}"
    return f"{d:+,.0f}"


# ---------------- What-if planner tab ----------------
def planner():
    if not ensure_warehouse():
        return
    promos = query(f"""
      SELECT promo_id, sku_id, sku_name, category, promo_type, discount_pct, display_flag, feature_ad_flag,
             start_date, end_date, COUNT(*) AS stores,
             SUM(legacy_plan_units) / SUM(forecast_units) AS plan_coverage
      FROM {CATALOG}.gold.planned_promo_forecast
      WHERE status = 'Planned' AND legacy_plan_units IS NOT NULL
      GROUP BY promo_id, sku_id, sku_name, category, promo_type, discount_pct, display_flag, feature_ad_flag, start_date, end_date
      ORDER BY plan_coverage ASC NULLS LAST""")  # most under-planned first
    if promos.empty:
        st.error("No planned promotions found. Run steps 02-03 first (pipeline and forecast notebook).")
        return

    st.caption(f"Compare scenarios side by side. Promotion-aware forecast from Model Serving; supply from today's legacy-style plan. Data as of {AS_OF}.")

    # ---------------- 1. Promotion ----------------
    promos["label"] = promos.apply(lambda r: f"{r.start_date} · {r.sku_name} · {int(round(r.discount_pct * 100))}% off · "
                                             f"{r.stores} stores · plan covers {r.plan_coverage:.0%} of forecast", axis=1)
    # Cascading filters: Category -> Product -> Promotion (all driven from the promos already loaded)
    ALL_CAT, ALL_PROD = "All categories", "All products"
    st.markdown("**1 · Promotion**")
    f_cat, f_prod, f_promo = st.columns([1, 1.3, 2.7])

    cat_opts = [ALL_CAT] + sorted(promos.category.dropna().unique().tolist())
    if st.session_state.get("f_category") not in cat_opts:
        st.session_state.f_category = ALL_CAT
    category = f_cat.selectbox("Category", cat_opts, key="f_category")
    by_cat = promos if category == ALL_CAT else promos[promos.category == category]

    prod_opts = [ALL_PROD] + sorted(by_cat.sku_name.dropna().unique().tolist())
    if st.session_state.get("f_product") not in prod_opts:  # category changed: product no longer valid
        st.session_state.f_product = ALL_PROD
    product = f_prod.selectbox("Product", prod_opts, key="f_product")
    filtered = by_cat if product == ALL_PROD else by_cat[by_cat.sku_name == product]

    promo_ids = filtered.promo_id.drop_duplicates().tolist()  # keeps the most-under-planned-first order
    if st.session_state.get("f_promo") not in promo_ids:
        st.session_state.f_promo = promo_ids[0]
    labels = promos.drop_duplicates("promo_id").set_index("promo_id").label
    promo_id = f_promo.selectbox(f"Promotion ({len(promo_ids)})", promo_ids, key="f_promo",
                                 format_func=lambda pid: labels[pid])
    p = promos[promos.promo_id == promo_id].iloc[0]
    orig_days = int((pd.to_datetime(p.end_date) - pd.to_datetime(p.start_date)).days) + 1
    base = {"name": "As scheduled", "discount": float(p.discount_pct), "display": bool(p.display_flag),
            "feature": bool(p.feature_ad_flag), "days": 7 if orig_days < 8 else 14, "build": 0}

    if st.session_state.get("promo_id") != p.promo_id:  # new promotion: reset scenarios and results
        st.session_state.promo_id = p.promo_id
        st.session_state.pop("results", None)
        for tag in ("A", "B"):
            for k in ("discount", "display", "feature", "days", "build"):
                st.session_state[f"{tag}_{k}"] = base[k]

    # ---------------- 2. Scenarios ----------------
    st.markdown("**2 · Scenarios**")
    col_base, col_a, col_b = st.columns(3)
    with col_base:
        with st.container(border=True):
            st.markdown("##### As scheduled")
            st.caption("Today's plan, read-only")
            st.markdown(f"Discount: **{base['discount']:.0%}**  \nEndcap display: **{'Yes' if base['display'] else 'No'}**  \n"
                        f"Circular / digital ad: **{'Yes' if base['feature'] else 'No'}**  \nDuration: **{base['days']} days**  \n"
                        f"Stock build: **0%** (legacy plan)")


    def scenario_inputs(tag, default_name):
        with st.container(border=True):
            name = st.text_input("Scenario name", default_name, key=f"{tag}_name")
            c1, c2 = st.columns(2)
            with c1:
                st.slider("Discount", 0.05, 0.50, step=0.05, format="%.2f", key=f"{tag}_discount")
                st.select_slider("Duration (days)", [7, 14], key=f"{tag}_days")
            with c2:
                st.slider("Stock build over legacy plan (%)", 0, 100, step=5, key=f"{tag}_build")
                st.checkbox("Endcap display", key=f"{tag}_display")
                st.checkbox("Circular / digital ad", key=f"{tag}_feature")
        return {"name": name or default_name, **{k: st.session_state[f"{tag}_{k}"] for k in ("discount", "display", "feature", "days", "build")}}


    with col_a:
        sa = scenario_inputs("A", "Scenario A")
    with col_b:
        sb = scenario_inputs("B", "Scenario B")
    scenarios = [base, sa, sb]

    b1, b2, b3, _ = st.columns([1.2, 1.6, 1.2, 4])
    run = b1.button("Run comparison", type="primary", use_container_width=True)
    exec_choice = b2.selectbox("Scenario to execute", [sa["name"], sb["name"]], label_visibility="collapsed")
    execute = b3.button("Execute", use_container_width=True, help="Placeholder: would send the chosen plan to the execution layer.")

    # ---------------- Data for the chosen promotion ----------------
    stores_df = query(f"""
      SELECT ps.store_id, s.region, s.store_name
      FROM {CATALOG}.silver.promo_store ps JOIN {CATALOG}.silver.dim_store s ON ps.store_id = s.store_id
      WHERE ps.promo_id = '{p.promo_id}'""")
    rates = query(f"""
      SELECT store_id, AVG(legacy_forecast_units) AS legacy_rate
      FROM {CATALOG}.silver.store_sku_daily
      WHERE sku_id = '{p.sku_id}' AND on_promo AND date > DATE'{AS_OF}' - INTERVAL 90 DAYS
      GROUP BY store_id""").set_index("store_id").legacy_rate
    rates = rates.reindex(stores_df.store_id).fillna(rates.median())  # stores with no recent promo: median rate
    prod = query(f"SELECT regular_price, unit_cost FROM {CATALOG}.silver.dim_product WHERE sku_id = '{p.sku_id}'").iloc[0]

    if run:
        with st.spinner("Scoring all three on the forecast endpoint (first run after idle can take a few minutes)..."):
            stores = stores_df.store_id.tolist()
            try:
                st.session_state.results = [(s.copy(), evaluate(score(stores, p.sku_id, p.start_date, s), rates, s,
                                                                 prod.regular_price, prod.unit_cost)) for s in scenarios]
            except Exception as e:
                st.error(f"Couldn't get a forecast: {e}")
                return

    if execute:
        res = dict((s["name"], df) for s, df in st.session_state.get("results", []))
        chosen = sa if exec_choice == sa["name"] else sb
        if exec_choice in res:
            df = res[exec_choice]
            st.toast(f"Execution layer not connected. Would send **{exec_choice}** to replenishment: "
                     f"{df.supply_units.sum():,.0f} units across {len(df)} stores, {chosen['discount']:.0%} off, "
                     f"{chosen['days']} days.", icon="📤")
        else:
            st.toast("Run the comparison first, then execute a scenario.", icon="ℹ️")

    if "results" not in st.session_state:
        st.info("Set up Scenario A and Scenario B, then click **Run comparison**.")
        return

    results = st.session_state.results
    names = [s["name"] for s, _ in results]
    k_all = [kpis(df) for _, df in results]

    # ---------------- 3. Results ----------------
    st.markdown("**3 · Results** (changes are shown against the plan as scheduled)")
    cols = st.columns(3)
    for col, (s, _), k in zip(cols, results, k_all):
        with col:
            with st.container(border=True):
                st.markdown(f"##### {s['name']}")
                st.caption(f"{s['discount']:.0%} off · {'display' if s['display'] else 'no display'} · "
                           f"{'ad' if s['feature'] else 'no ad'} · {s['days']} days · +{s['build']}% stock")
                m1, m2 = st.columns(2)
                for i, (key, v) in enumerate(k.items()):
                    d = None if s is results[0][0] else fmt_delta(key, v - k_all[0][key])
                    (m1 if i % 2 == 0 else m2).metric(key, fmt_value(key, v), d,
                                                     delta_color="inverse" if key in LOWER_IS_BETTER else "normal")

    # Comparison table: the one view to talk through
    table = pd.DataFrame({n: {key: fmt_value(key, v) for key, v in k.items()} for n, k in zip(names, k_all)})
    best_margin = names[int(np.argmax([k["Margin"] for k in k_all]))]
    best_osa = names[int(np.argmax([k["Projected OSA"] for k in k_all]))]
    left, right = st.columns([2, 3])
    with left:
        st.markdown("##### Side by side")
        st.dataframe(table, use_container_width=True)
        st.success(f"Highest margin: **{best_margin}** · Best availability: **{best_osa}**")
    with right:
        st.markdown("##### Projected availability by store")
        osa = pd.DataFrame({n: df.set_index("store_id").projected_osa * 100 for n, (_, df) in zip(names, results)})
        osa.index = osa.index.map(stores_df.set_index("store_id").store_name)
        st.bar_chart(osa, stack=False, y_label="Projected OSA (%)", height=320)

    # Per-scenario detail
    st.markdown("##### Demand vs. supply by store")
    for tab, (s, df) in zip(st.tabs(names), results):
        with tab:
            d = df.merge(stores_df, on="store_id")
            c1, c2 = st.columns([3, 2])
            c1.bar_chart(d.set_index("store_name")[["demand_units", "supply_units"]], stack=False, height=280)
            at_risk = d[d.projected_osa < TARGET_OSA].sort_values("projected_osa")[
                ["store_name", "region", "projected_osa", "demand_units", "supply_units"]]
            c2.caption(f"{len(at_risk)} of {len(d)} stores below {TARGET_OSA:.0%} projected OSA")
            c2.dataframe(at_risk.style.format({"projected_osa": "{:.0%}", "demand_units": "{:,.0f}", "supply_units": "{:,.0f}"}),
                         hide_index=True, use_container_width=True)
            demand, supply = d.demand_units.sum(), d.supply_units.sum()
            legacy_supply = supply / (1 + s["build"] / 100)
            needed_build = max(demand / max(legacy_supply, 1) - 1, 0)
            if supply >= demand:
                c2.success(f"Supply covers forecast demand overall ({s['build']}% stock build).")
            else:
                c2.warning(f"Supply is {demand - supply:,.0f} units short of forecast demand. A stock build of about "
                           f"{needed_build:.0%} over the legacy plan covers it (now {s['build']}%).")

    st.caption("Projected OSA = share of promo days before planned supply runs out at forecast demand (no mid-promo replenishment). "
               "Supply = legacy-style plan (each store's average legacy promo forecast, last 90 days) × duration × (1 + stock build). "
               "Execute is a placeholder and sends nothing.")


# ---------------- Genie agent tab ----------------
SUGGESTED = [
    "How did promo on-shelf availability change after January 2026?",
    "Why are we stocking out during promotions?",
    "Which categories are hurting most?",
    "Which promotions should we fix this week?",
]


def _numeric(df):
    for c in df.columns:
        conv = pd.to_numeric(df[c], errors="coerce")
        if conv.notna().sum() == df[c].notna().sum():  # convert only fully numeric columns
            df[c] = conv
    return df


def ask_genie(question):
    """Send one question to the Genie agent; return the reply as a list of parts to render."""
    w = ws()
    if st.session_state.genie_conv is None:
        msg = w.genie.start_conversation_and_wait(GENIE_SPACE_ID, question)
        st.session_state.genie_conv = msg.conversation_id
    else:
        msg = w.genie.create_message_and_wait(GENIE_SPACE_ID, st.session_state.genie_conv, question)
    msg_id = getattr(msg, "message_id", None) or msg.id
    parts = []
    for att in msg.attachments or []:
        if getattr(att, "text", None) and att.text.content:
            parts.append({"type": "text", "content": att.text.content})
        if getattr(att, "query", None):
            df, err = None, None
            try:
                r = w.genie.get_message_attachment_query_result(GENIE_SPACE_ID, msg.conversation_id, msg_id, att.attachment_id)
                sr = r.statement_response
                cols = [c.name for c in sr.manifest.schema.columns]
                df = _numeric(pd.DataFrame((sr.result.data_array if sr.result else None) or [], columns=cols))
            except Exception as e:
                err = str(e)
            parts.append({"type": "query", "title": att.query.title, "description": att.query.description,
                          "sql": att.query.query, "df": df, "error": err})
        sq = getattr(att, "suggested_questions", None)
        if sq and getattr(sq, "questions", None):
            parts.append({"type": "suggestions", "questions": list(sq.questions)})
    if getattr(msg, "error", None) and not parts:
        parts.append({"type": "text", "content": f"Genie couldn't answer: {msg.error.error if hasattr(msg.error, 'error') else msg.error}"})
    if not parts:
        parts.append({"type": "text", "content": "Genie returned no answer. Try rephrasing the question."})
    return parts


def render_reply(parts, key):
    for i, part in enumerate(parts):
        if part["type"] == "text":
            st.markdown(part["content"])
        elif part["type"] == "query":
            if part.get("description"):
                st.markdown(part["description"])
            if part.get("error"):
                st.warning(f"Couldn't load the result: {part['error']}")
            elif part.get("df") is not None:
                st.dataframe(part["df"], hide_index=True, use_container_width=True)
            if part.get("sql"):
                with st.expander("Show the SQL Genie ran"):
                    st.code(part["sql"], language="sql")
        elif part["type"] == "suggestions":
            st.caption("Follow-up questions:")
            for j, q in enumerate(part["questions"][:3]):
                if st.button(q, key=f"sugg_{key}_{i}_{j}"):
                    st.session_state.genie_pending = q
                    st.rerun()


def genie_chat():
    if not GENIE_SPACE_ID:
        st.error("GENIE_SPACE_ID is empty. In the app's **Resources**, add the RetailX Promo Analyst Genie space with the key "
                 "`genie-space` and permission *Can run*, then redeploy.")
        return
    st.session_state.setdefault("genie_history", [])
    st.session_state.setdefault("genie_conv", None)
    head, reset = st.columns([6, 1])
    head.caption("Ask in plain English about promotions, revenue, availability and forecast accuracy. "
                 "Answers come from RetailX’s governed gold tables, and each one shows the SQL Genie ran.")
    if reset.button("New conversation", use_container_width=True):
        st.session_state.genie_history, st.session_state.genie_conv = [], None
        st.rerun()

    if not st.session_state.genie_history:
        st.markdown("**Try one of these:**")
        cols = st.columns(len(SUGGESTED))
        for c, q in zip(cols, SUGGESTED):
            if c.button(q, use_container_width=True, key=f"start_{q}"):
                st.session_state.genie_pending = q
                st.rerun()

    for n, turn in enumerate(st.session_state.genie_history):
        with st.chat_message(turn["role"], avatar="🧑‍💼" if turn["role"] == "user" else "📊"):
            if turn["role"] == "user":
                st.markdown(turn["content"])
            else:
                render_reply(turn["parts"], n)

    typed = st.chat_input(f"Ask {GENIE_NAME} a question...", key="genie_input")
    question = typed or st.session_state.pop("genie_pending", None)
    if question:
        st.session_state.genie_history.append({"role": "user", "content": question})
        with st.chat_message("user", avatar="🧑‍💼"):
            st.markdown(question)
        with st.chat_message("assistant", avatar="📊"):
            with st.spinner(f"{GENIE_NAME} is working on it..."):
                try:
                    parts = ask_genie(question)
                except Exception as e:
                    parts = [{"type": "text", "content": f"Couldn't reach the Genie agent: {e}. Check that the app has the "
                                                         f"Genie space resource (key `genie-space`, Can run) and redeploy."}]
            render_reply(parts, len(st.session_state.genie_history))
        st.session_state.genie_history.append({"role": "assistant", "parts": parts})


# ---------------- Page ----------------
logo_col, title_col = st.columns([1, 5], vertical_alignment="center")
if LOGO.exists():
    logo_col.image(str(LOGO), width=200)
title_col.title("What-If Promo Planner")
tab_plan, tab_chat = st.tabs(["What-if planner", f"Ask {GENIE_NAME}"])
with tab_plan:
    planner()
with tab_chat:
    genie_chat()
