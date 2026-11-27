# Databricks notebook source
# MAGIC %md
# MAGIC # 07 · Deploy the "RetailX Executive Control Tower" AI/BI dashboard
# MAGIC
# MAGIC Reads `RetailX_Executive_Control_Tower.lvdash.json` from this folder, fills in the workspace-specific values, and
# MAGIC creates (or updates) and publishes the dashboard through the Lakeview API.
# MAGIC
# MAGIC | Placeholder in the JSON | Filled with |
# MAGIC |---|---|
# MAGIC | `__GENIE_SPACE_ID__` | The Genie space ID from step 06 (link on the *Promo Planning & Risk* page) |
# MAGIC | `__LOGO_URL__` | A workspace-export URL of `08_whatif_app/assets/retailx_logo.png` in this repo |
# MAGIC | `testretail.` | Your catalog, if you changed it |
# MAGIC
# MAGIC **Run this notebook from the repo's Git folder** (it reads files next to it). Prerequisites: steps 02, 03, 05 and 06.
# MAGIC Afterwards, link the Genie space to the dashboard's **Ask Genie** button (last cell).

# COMMAND ----------

# MAGIC %pip install --quiet --upgrade databricks-sdk

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("genie_space_id", "", "Genie space ID (step 06)")
dbutils.widgets.text("warehouse_id", "", "SQL warehouse ID (blank = first serverless)")
dbutils.widgets.text("catalog", "testretail", "Catalog")
dbutils.widgets.text("dashboard_name", "RetailX Executive Control Tower", "Dashboard name")
dbutils.widgets.text("parent_path", "", "Workspace folder for the dashboard (blank = your home)")

GENIE_SPACE_ID = dbutils.widgets.get("genie_space_id").strip()
WAREHOUSE_ID = dbutils.widgets.get("warehouse_id").strip()
CATALOG = dbutils.widgets.get("catalog").strip()
NAME = dbutils.widgets.get("dashboard_name").strip()
PARENT = dbutils.widgets.get("parent_path").strip()

if not GENIE_SPACE_ID:
    print("WARNING: no Genie space ID given. The 'Open RetailX Promo Analyst' link on the dashboard won't work until you set it.")

# COMMAND ----------

import json, os
from urllib.parse import quote
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
me = w.current_user.me().user_name
PARENT = PARENT or f"/Users/{me}"

# Locate this repo from the notebook's own path
nb_path = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
here = os.path.dirname(nb_path)                      # .../<repo>/07_dashboard
repo = os.path.dirname(here)                         # .../<repo>
json_file = f"/Workspace{here}/RetailX_Executive_Control_Tower.lvdash.json"
logo_ws_path = f"{repo}/08_whatif_app/assets/retailx_logo.png"

# Logo: served by the workspace export endpoint (viewers need read access to the file)
host = w.config.host.rstrip("/")
logo_url = (f"{host}/ajax-api/2.0/workspace/export?path={quote(logo_ws_path, safe='/')}"
            f"&direct_download=true&format=AUTO&o={w.get_workspace_id()}")

# Warehouse: first serverless one if not given
if not WAREHOUSE_ID:
    whs = [x for x in w.warehouses.list() if x.enable_serverless_compute]
    if not whs:
        raise ValueError("No serverless SQL warehouse found: set the warehouse_id widget.")
    WAREHOUSE_ID = whs[0].id
    print(f"Using warehouse {whs[0].name} ({WAREHOUSE_ID})")

serialized = open(json_file).read()
serialized = serialized.replace("__LOGO_URL__", logo_url)
serialized = serialized.replace("__GENIE_SPACE_ID__", GENIE_SPACE_ID or "__GENIE_SPACE_ID__")
if CATALOG != "testretail":
    serialized = serialized.replace("testretail.", f"{CATALOG}.")
json.loads(serialized)  # still valid JSON
print(f"Dashboard JSON ready ({len(serialized):,} chars). Logo: {logo_ws_path}")

# COMMAND ----------

# Create or update (matched by name in the target folder), then publish with embedded credentials
from databricks.sdk.service.dashboards import Dashboard

existing_id = None
try:
    st = w.workspace.get_status(f"{PARENT}/{NAME}.lvdash.json")
    existing_id = getattr(st, "resource_id", None)
except Exception:
    pass

dash = Dashboard(display_name=NAME, serialized_dashboard=serialized, warehouse_id=WAREHOUSE_ID, parent_path=PARENT)
if existing_id:
    d = w.lakeview.update(dashboard_id=existing_id,
                          dashboard=Dashboard(display_name=NAME, serialized_dashboard=serialized, warehouse_id=WAREHOUSE_ID))
    print(f"Updated dashboard {d.dashboard_id}")
else:
    d = w.lakeview.create(dashboard=dash)
    print(f"Created dashboard {d.dashboard_id}")

w.lakeview.publish(dashboard_id=d.dashboard_id, embed_credentials=True, warehouse_id=WAREHOUSE_ID)
url = f"{host}/dashboardsv3/{d.dashboard_id}/published"
displayHTML(f'Published: <a href="{url}" target="_blank">{url}</a>')

# COMMAND ----------

# MAGIC %md
# MAGIC ### Last step (UI): turn on the dashboard's **Ask Genie** button
# MAGIC 1. Open the dashboard (draft) → **Publish** (or **Share → Settings**, depending on your workspace version).
# MAGIC 2. Turn on **Enable Genie** and choose **Link existing Genie space**.
# MAGIC 3. Paste the space URL: `https://<workspace>/genie/rooms/<GENIE_SPACE_ID>` → **Publish**.
# MAGIC
# MAGIC If you skip this, Databricks auto-generates a companion Genie space from the dashboard's datasets instead,
# MAGIC without the curated instructions and example SQL from step 06.
