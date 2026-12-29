import base64
import hashlib
import html
import io
import os
import re
from decimal import Decimal, ROUND_HALF_UP
from datetime import date
from urllib.parse import urlencode, quote, urlsplit, urlunsplit
import pandas as pd
import qrcode
import streamlit as st
from streamlit.components.v1 import html as component_html
from dining import DiningStore
from v3_store import V3Store, PAGES, DIETS, workspace_permissions
from business_ai import AIStore
from ai_ui import copilot_ui
from v3_ui import role_users_ui, audit_ui, categories_ui, payment_dashboard, filtered_menu, dish_details, takeaway_collections, recommendations, menu_page
from dining_ui import customer_group, staff_bills, seat_settings, staff_cancel_form
from store import Store, RuleError, STAGES, SERVICE_REASONS, MAX_INSTRUCTION, ident, today, schema_startup_detail
from presentation import encode_image, chime, receipt_pdf, instruction_groups, menu_thumbnail
from login_presentation import login_styles, login_header, login_features
from dashboard_presentation import dashboard_styles, performance_header, performance_cards, feature_card, FEATURES
from analytics_presentation import analytics_styles, analytics_header, sales_summary, sales_chart, stock_summary, stock_row
from order_activity_presentation import activity_styles, activity_header, activity_summary, activity_filter, order_cards, LABELS
from staff_presentation import WORKSPACES, workspace_styles, workspace_header, section_header, process_steps, stock_totals, inventory_table
from gold_theme import gold_theme_styles

st.set_page_config(page_title="Smart Dine | AIOLUTION", page_icon="🍽️", layout="wide")
st.markdown("""<style>
.block-container {max-width:1200px;padding-top:2rem;padding-bottom:3rem}
[data-testid="stMetric"] {background:#172638;border:1px solid #284057;border-radius:16px;padding:16px}
[data-testid="stMetricLabel"] {color:#a8becb}
[data-testid="stMetricValue"] {color:#7ee9d4}
.stButton button {min-height:44px;border-radius:12px;font-weight:650}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:16px}
h1,h2,h3 {letter-spacing:-.025em}
.hero .brand {font-weight:850;letter-spacing:-.035em;font-size:clamp(1.9rem,4vw,3rem);line-height:1.12;color:#8af3de;margin:0;padding:0;overflow-wrap:anywhere}
.hero .brand span {color:#f3f7fa;font-weight:700}
.hero {background:radial-gradient(ellipse at top right,#235b51 0%,transparent 55%),linear-gradient(115deg,#172638,#153a39);border:1px solid #315354;border-radius:22px;padding:24px;margin-bottom:20px}
.hero .hero-title {margin:12px 0 0;padding:0;font-size:1.45rem;font-weight:650;line-height:1.3;color:#f3f7fa}
.hero p {color:#b7d5d3;margin:5px 0 0}
.dish-photo {width:100%;height:180px;object-fit:cover;border-radius:13px;background:#263946;display:block}\n.dish-placeholder {height:180px;display:grid;place-items:center;border-radius:13px;background:#263946;font-size:3rem}\n.ready-alert {display:flex;align-items:center;gap:14px;box-sizing:border-box;width:100%;padding:16px;margin:10px 0 14px;background:#123b29;border:1px solid #49dc83;border-radius:14px;color:#dcfce7}
.ready-light {width:17px;height:17px;flex:0 0 17px;border-radius:50%;background:#4ade80;box-shadow:0 0 12px #4ade80;animation:smartdine-ready-blink 1.4s ease-in-out infinite}
.ready-alert strong {display:block;font-size:1.18rem;line-height:1.3;color:#dcfce7}
.ready-alert small {display:block;margin-top:3px;color:#bbf7d0}
@keyframes smartdine-ready-blink {0%,100% {opacity:1} 50% {opacity:.28}}
@media(prefers-reduced-motion:reduce){.ready-light{animation:none}}
[data-testid="stVerticalBlockBorderWrapper"] {border-color:#2c4053}
.table-badge {display:inline-block;border:1px solid #317a70;border-radius:999px;background:#123a39;color:#b8fff1;padding:8px 14px;font-weight:700;margin:4px 0 10px}
.hero-logo {width:64px;height:64px;object-fit:contain;border-radius:12px;background:#f4f9f8;float:right;margin-left:12px}
@media(max-width:600px){.block-container{padding:1rem}.hero{padding:16px}.hero .brand{font-size:clamp(1.65rem,7vw,2.2rem)}.hero .hero-title{font-size:1.2rem}.hero-logo{width:48px;height:48px}.dish-photo,.dish-placeholder{height:168px}}

/* Theme-aware surfaces follow Streamlit's selected light/dark appearance. */
[data-testid="stMetric"] {background:var(--secondary-background-color);border:1px solid #087f7040;border-top:3px solid #087f70;box-shadow:0 3px 12px #0f766e0c}
[data-testid="stMetric"]:nth-child(2) {border-top-color:#ea580c}
[data-testid="stMetricLabel"],[data-testid="stMetricValue"] {color:var(--text-color)}
[data-testid="stHorizontalBlock"] > div:nth-child(2) [data-testid="stMetric"] {border-top-color:#ea580c}
[data-testid="stHorizontalBlock"] > div:nth-child(3) [data-testid="stMetric"] {border-top-color:#2563eb}
[data-testid="stHorizontalBlock"] > div:nth-child(4) [data-testid="stMetric"] {border-top-color:#d97706}
.hero {background:linear-gradient(115deg,#075e54,#087f70);border:1px solid #087f70;box-shadow:0 5px 18px #087f7020}
.hero .brand {color:#fff3c4}
.hero .hero-title,.hero .brand span {color:#ffffff}
.hero p {color:#e0f7f3}
.dish-photo,.dish-placeholder {background:var(--secondary-background-color)}
[data-testid="stVerticalBlockBorderWrapper"] {border-color:#64748b40}
.table-badge {background:#e0f2ed;color:#075e54;border-color:#99d5c7}
.ready-alert {background:#dcfce7;border-color:#22a06b;color:#14532d}
.ready-alert strong,.ready-alert small {color:#14532d}
.stButton button[kind="primary"],[data-testid="stFormSubmitButton"] button[kind="primary"] {background:#c2410c;border-color:#c2410c;color:#fff}
.stButton button[kind="primary"]:hover,[data-testid="stFormSubmitButton"] button[kind="primary"]:hover {background:#9a3412;border-color:#9a3412;color:#fff}

/* Premium dashboard: explicitly paired foreground/background colors. */
.stApp {background:var(--background-color);color:var(--text-color)}
[data-testid="stSidebar"] {background:linear-gradient(165deg,#14233e,#203957);color:#f8fafc}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] label,[data-testid="stSidebar"] label p,
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {color:#f8fafc}
[data-testid="stSidebar"] button {background:#284564;color:#ffffff;border-color:#7892ad}
.hero {background:linear-gradient(115deg,#172554,#075e54 85%);border:0;box-shadow:0 8px 24px #17255425}
.hero .brand {color:#fde68a}
[data-testid="stVerticalBlockBorderWrapper"] {border:1px solid #64748b40;background:var(--secondary-background-color);box-shadow:0 3px 12px #1e293b09}
.sd-kpi {box-sizing:border-box;min-height:112px;padding:17px 19px;border-radius:16px;color:#ffffff;box-shadow:0 6px 16px #17255420;margin:4px 0 12px;overflow-wrap:anywhere}
.sd-kpi-label {font-size:.87rem;font-weight:650;color:#ffffff;line-height:1.4}
.sd-kpi-value {font-size:clamp(1.35rem,3vw,2rem);font-weight:800;line-height:1.25;margin-top:8px;color:#ffffff}
.sd-teal {background:linear-gradient(135deg,#075e54,#087f70)}
.sd-blue {background:linear-gradient(135deg,#1e3a8a,#2455b5)}
.sd-purple {background:linear-gradient(135deg,#4c1d95,#7042b5)}
.sd-amber {background:linear-gradient(135deg,#92400e,#b45309)}
.sd-green {background:linear-gradient(135deg,#14532d,#15803d)}
.sd-navy {background:linear-gradient(135deg,#172554,#334e75)}
@media(max-width:600px){.sd-kpi{min-height:94px;padding:12px 14px}.sd-kpi-value{font-size:1.4rem}}
/* Keep the optional native dark appearance readable. */
@media(prefers-color-scheme:dark){.stApp{background:var(--background-color);color:var(--text-color)}[data-testid="stVerticalBlockBorderWrapper"]{background:var(--secondary-background-color);border-color:#64748b66}}

.table-badge {background:#9a3412;color:#ffffff;border:1px solid #9a3412;font-weight:800;border-radius:9px}
.sd-order-head {background:#172554;color:#ffffff;border-radius:10px;padding:12px;margin:6px 0 10px;font-weight:750}
.sd-status {display:inline-block;padding:8px 14px;border-radius:8px;color:#ffffff;font-weight:800;margin:4px 0 10px}
.sd-status-new {background:#1d4ed8}
.sd-status-preparing {background:#c2410c}
.sd-status-ready {background:#15803d}
.sd-status-served {background:#475569}
.sd-receipt {background:#eff6ff;color:#172554;border:1px solid #cbd5e1;border-radius:12px;overflow:hidden;margin:8px 0 12px}
.sd-receipt-row {display:flex;justify-content:space-between;gap:12px;padding:10px 14px;border-bottom:1px solid #cbd5e1;color:#172554;font-weight:650}
.sd-receipt-total {display:flex;justify-content:space-between;gap:12px;background:#075e54;color:#ffffff;padding:14px;font-weight:800}
[class*="st-key-kitchen_new_"] button {background:#1d4ed8!important;border-color:#1d4ed8!important;color:#fff!important}
[class*="st-key-kitchen_preparing_"] button {background:#c2410c!important;border-color:#c2410c!important;color:#fff!important}
[class*="st-key-kitchen_ready_"] button {background:#15803d!important;border-color:#15803d!important;color:#fff!important}
[class*="st-key-billing_order_"] [data-testid="stExpander"] summary {background:#9a3412;color:#fff;border-radius:8px;font-weight:800}
[class*="st-key-billing_order_"] [data-testid="stExpander"] summary p,
[class*="st-key-billing_order_"] [data-testid="stExpander"] summary svg {color:#fff!important;font-weight:800}

/* Readability: explicit contrast for receipts and download actions. */
[data-testid="stMarkdownContainer"] p,[data-testid="stWidgetLabel"] p {font-size:1rem;line-height:1.55}
[data-testid="stCaptionContainer"] p {font-size:.9rem;line-height:1.45}
.table-badge,.sd-status,.sd-order-head {font-size:1.05rem;font-weight:800}
.sd-receipt-row {font-size:1rem;line-height:1.5;font-weight:700;color:#172554;background:#eff6ff}
.sd-receipt-total {font-size:1.375rem;line-height:1.4;font-weight:800}
[data-testid="stExpander"] summary p {font-size:1rem;font-weight:700}
[data-testid="stDownloadButton"] button {background:#1e40af!important;color:#fff!important;border:1px solid #1e40af!important;border-radius:9px;min-height:44px;padding:10px 16px;font-weight:750}
[data-testid="stDownloadButton"] button p {color:#fff!important;font-size:1rem;font-weight:750}
[data-testid="stDownloadButton"] button:hover {background:#1e3a8a!important}
[class*="st-key-pdf_"] [data-testid="stDownloadButton"] button,[class*="st-key-customer_pdf_"] [data-testid="stDownloadButton"] button {background:#5b21b6!important;border-color:#5b21b6!important}
[class*="st-key-pdf_"] [data-testid="stDownloadButton"] button:hover,[class*="st-key-customer_pdf_"] [data-testid="stDownloadButton"] button:hover {background:#4c1d95!important}

.sd-stock-alert {display:flex;align-items:center;gap:14px;padding:16px;border-radius:12px;margin:8px 0;color:#fff;font-size:1rem;font-weight:700}
.sd-stock-alert b {margin-left:auto;font-size:1.2rem;white-space:nowrap}
.sd-stock-critical {background:#991b1b}
.sd-stock-warning {background:#92400e}
.sd-stock-dot {width:15px;height:15px;border-radius:50%;background:#fff;flex:none}
.sd-stock-critical .sd-stock-dot {animation:sd-stock-pulse 1.5s ease-in-out infinite}
@keyframes sd-stock-pulse {0%,100% {box-shadow:0 0 0 0 #ffffff99} 50% {box-shadow:0 0 0 7px #ffffff22}}
@media(prefers-reduced-motion:reduce){.sd-stock-critical .sd-stock-dot{animation:none}}

.sd-report-scroll {overflow-x:auto;max-width:100%;border-radius:10px;margin:10px 0 18px}
.sd-report {width:100%;border-collapse:collapse;font-size:16px;line-height:1.5}
.sd-report th {background:#172554!important;color:#fff!important;font-size:18px;font-weight:800!important;text-align:left;padding:12px 14px;white-space:nowrap}
.sd-report td {background:#fff;color:#172554!important;font-size:16px;font-weight:700!important;padding:11px 14px;border-bottom:1px solid #cbd5e1;vertical-align:top}
.sd-report tr:nth-child(even) td {background:#e8eff8}
.sd-report td.sd-table-name {background:#9a3412!important;color:#fff!important;white-space:nowrap}
.sd-preferences {background:#fff7ed;border-left:5px solid #c2410c;color:#7c2d12;padding:10px 14px;font-weight:700;overflow-wrap:anywhere}
.sd-preferences strong {display:block;color:#7c2d12;margin-bottom:4px}
.sd-service-alert {border-radius:10px;padding:14px;margin:8px 0;background:#991b1b;color:#fff;font-weight:750}
.sd-service-alert.ack {background:#075e54}
.sd-service-light {display:inline-block;width:13px;height:13px;margin-right:8px;vertical-align:baseline;background:#fff;border-radius:50%;animation:sd-service-pulse 1.3s ease-in-out infinite}
@keyframes sd-service-pulse {0%,100%{opacity:1;box-shadow:0 0 0 0 #fff9} 50%{opacity:.65;box-shadow:0 0 0 7px #ffffff22}}
@media(prefers-reduced-motion:reduce){.sd-service-light{animation:none}}
.sd-takeaway {display:inline-block;background:#1e40af;color:#fff;padding:8px 14px;border-radius:9px;font-weight:800;margin:4px 0 10px}
</style>""", unsafe_allow_html=True)
st.markdown(gold_theme_styles(),unsafe_allow_html=True)

def cfg(k,default=""):
    try: return os.environ.get(k) or st.secrets.get(k,default)
    except Exception: return os.environ.get(k,default)

dburl=cfg("SMARTDINE_V2_DEV_DATABASE_URL")
demo=not dburl
ai_plan=str(cfg("SMARTDINE_PLAN","AI_PRO" if demo else "PRO")).upper()
ai_enabled=str(cfg("AI_API_ENABLED","false")).lower()=="true"
rid=cfg("RESTAURANT_ID","demo-restaurant")
rname=cfg("RESTAURANT_NAME","AIOLUTION Kitchen")
_app_url=urlsplit(cfg("APP_URL","http://localhost:8501").strip())
base=urlunsplit((_app_url.scheme,_app_url.netloc,_app_url.path.rstrip("/")+"/","",""))
payment_mode=cfg("PAYMENT_MODE","simulation" if demo else "")
owner_password=cfg("OWNER_PASSWORD","owner-demo" if demo else "")
if not demo and (payment_mode!="simulation" or len(owner_password)<16 or owner_password.startswith("REPLACE") or not base.startswith("https://") or "YOUR-APP" in base):
    st.error("Configuration incomplete. Supply an initial OWNER_PASSWORD (at least 16 characters), HTTPS APP_URL and PAYMENT_MODE=simulation.")
    st.stop()

class StartupFailure(Exception):
    """Only sanitized, fixed diagnostic metadata crosses the cache boundary."""
    def __init__(self, stage, exc):
        # Store.init is called via super() from init_v3. Identify that phase
        # using frame metadata only, never format or print the traceback.
        if stage == "v3_staff_setup":
            tb = exc.__traceback__
            while tb is not None:
                code = tb.tb_frame.f_code
                if os.path.basename(code.co_filename) == "store.py" and code.co_name == "init":
                    stage = "database_schema"
                    break
                tb = tb.tb_next
        self.stage = stage
        self.operation, self.statement_number = schema_startup_detail(exc)
        self.hint = database_error_hint(exc, self.operation)
        if stage == "ai_subscription" and isinstance(exc, RuleError):
            self.hint = "DB13 — Invalid AI subscription plan or quota configuration."
        self.exception_type = type(exc).__name__
        state = getattr(exc, "sqlstate", None)
        self.sqlstate = state if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state) else "none"
        super().__init__(self.hint)

def startup_step(stage, operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except StartupFailure:
        raise
    except Exception as exc:
        raise StartupFailure(stage, exc) from None

@st.cache_resource
def connect(url,restaurant,name,seed,_owner_password,plan,daily,monthly):
    d=startup_step("store_creation", AIStore, url, path="smart_dine_v2_demo.db")
    examples=[("kitchen","Kitchen",cfg("KITCHEN_PASSWORD","kitchen-demo")),("billing","Cashier",cfg("BILLING_PASSWORD","billing-demo"))] if not url else None
    startup_step("v3_staff_setup", d.init_v3, restaurant,name,seed,_owner_password,examples)
    startup_step("ai_subscription", d.init_ai, restaurant,plan,daily,monthly)
    return d

def database_error_hint(exc, operation="unknown"):
    # Never display or log raw exception text: it can contain connection secrets.
    state = getattr(exc, "sqlstate", None)
    msg = str(exc).lower()
    if isinstance(exc, ImportError):
        return "DB01 — PostgreSQL driver unavailable. Check deployment dependencies."
    if isinstance(exc, FileNotFoundError):
        return "DB02 — Database schema file is missing from the deployment."
    if state in ("28P01", "28000") or any(s in msg for s in ("password authentication failed", "authentication failed", "wrong password", "invalid password", "sasl authentication")):
        return "DB03 — Database authentication failed. Check the database password and URL encoding."
    if any(s in msg for s in ("tenant or user not found", "invalid tenant", "tenant not found", "user not found")):
        return "DB04 — Pooler could not find the project or user. Copy a fresh Session pooler URI from Supabase."
    if any(s in msg for s in ("invalid connection", "invalid uri", "invalid percent", "invalid dsn", "missing", "invalid port", "unterminated", "invalid integer value", "invalid sslmode")) and not state:
        return "DB05 — Connection configuration could not be parsed. Check the complete database URI."
    if state == "42501" or "permission denied" in msg:
        return "DB06 — Database permissions prevented SmartDine from initializing."
    if any(s in msg for s in ("could not translate host", "name or service not known", "name resolution", "nodename nor servname")):
        return "DB07 — Database hostname could not be resolved. Check the Session pooler host."
    if any(s in msg for s in ("timeout", "timed out", "network is unreachable", "connection refused", "no route to host", "server closed the connection", "connection reset")):
        return "DB08 — Database network connection failed. Check project health and the Session pooler endpoint."
    if "ssl" in msg or "tls" in msg or "certificate" in msg:
        return "DB09 — Database TLS connection failed. Check the SSL configuration."
    if state and state.startswith(("42", "23")):
        return "DB10 — Database schema setup failed. Check existing schema and permissions."
    if not state and type(exc).__name__ == "ProgrammingError":
        if operation == "postgres_connect":
            return "DB14 — PostgreSQL driver rejected connection setup. Check the complete Session pooler URI without exposing its password."
        if ("placeholder" in msg and ("query" in msg or "parameter" in msg)) or "can't adapt type" in msg or "cannot adapt type" in msg:
            return "DB15 — PostgreSQL driver rejected SQL parameter binding."
        if operation in ("create_schema", "execute_schema_statement", "insert_restaurant", "seed_tables", "seed_menu"):
            return "DB16 — PostgreSQL driver rejected a schema initialization operation before providing SQLSTATE."
    if isinstance(exc, ValueError):
        return "DB11 — Database configuration contains an invalid value."
    return "DB12 — Database initialization failed for another reason."

def report_startup_failure(failure):
    # No raw exception, traceback, connection URI, query or configuration value.
    print(
        f"SMARTDINE_STARTUP_ERROR stage={failure.stage} "
        f"code={failure.hint.split(' ', 1)[0]} "
        f"exception_type={failure.exception_type} sqlstate={failure.sqlstate} "
        f"operation={failure.operation} statement={failure.statement_number}",
        flush=True,
    )
    st.error("Database connection or schema setup failed.")
    st.info(failure.hint)
    st.caption(f"Initialization stage: {failure.stage} · Operation: {failure.operation} · Statement: {failure.statement_number}")
    st.stop()

try:
    daily, monthly = int(cfg("AI_DAILY_LIMIT",30)), int(cfg("AI_MONTHLY_LIMIT",500))
    db=connect(dburl,rid,rname,demo or str(cfg("SEED_DEMO_DATA","false")).lower()=="true",owner_password,ai_plan,daily,monthly)
except StartupFailure as failure:
    report_startup_failure(failure)
except Exception as exc:
    report_startup_failure(StartupFailure("configuration_or_cache", exc))

def money(n): return f"₹{n/100:,.2f}"
def kpi(target,label,value,tone="teal"):
    target.markdown(f'<div class="sd-kpi sd-{tone}"><div class="sd-kpi-label">{html.escape(str(label))}</div><div class="sd-kpi-value">{html.escape(str(value))}</div></div>',unsafe_allow_html=True)

def hero(title,subtitle,restaurant_id=None):
    brand=db.branding(restaurant_id or rid) or {"name":rname,"tagline":"","logo_b64":""}
    name=html.escape(brand["name"])
    tagline=html.escape(brand["tagline"] or subtitle)
    logo=brand["logo_b64"]
    logo_html=f'<img class="hero-logo" alt="Restaurant logo" src="data:image/jpeg;base64,{html.escape(logo,quote=True)}">' if logo else ""
    st.markdown(f'<div class="hero">{logo_html}<h1 class="brand">{name}</h1><h2 class="hero-title">{html.escape(title)}</h2><p>AIOLUTION SmartDine · {tagline}</p></div>',unsafe_allow_html=True)

def notice():
    st.caption("TEST MODE · Simulated Razorpay-style checkout. No real money is collected.")
    if demo: st.warning("Local demo storage and public demo staff passwords. Do not enter real customer or business data.")
def fail(e):
    st.error(str(e) if isinstance(e,RuleError) else "Operation could not be completed. Please retry or contact the administrator.")
def table_badge(label):
    st.markdown(f'<div class="table-badge">{html.escape(str(label))}</div>',unsafe_allow_html=True)

def order_badge(o):
    if o.get("order_type")=="TAKEAWAY":
        st.markdown(f'<div class="sd-takeaway">🛍️ {html.escape(o["label"])}</div>',unsafe_allow_html=True)
    else: table_badge(o["label"])

def status_badge(status,takeaway=False):
    labels={"NEW":"New order","PREPARING":"Preparing","READY":"Ready for collection" if takeaway else "Ready to serve","SERVED":"Collected" if takeaway else "Served"}
    tone=status.lower() if status in labels else "served"
    st.markdown(f'<div class="sd-status sd-status-{tone}">{html.escape(labels.get(status,str(status)))}</div>',unsafe_allow_html=True)

def report_table(data):
    frame=pd.DataFrame(data)
    if frame.empty:
        st.info("No records to display.")
        return
    headers="".join(f'<th scope="col">{html.escape(str(c))}</th>' for c in frame.columns)
    rows=[]
    for values in frame.itertuples(index=False,name=None):
        cells=[]
        for col,value in zip(frame.columns,values):
            cls=' class="sd-table-name"' if col=="Table" else ""
            cells.append(f'<td{cls}>{html.escape(str(value))}</td>')
        rows.append("<tr>"+"".join(cells)+"</tr>")
    st.markdown('<div class="sd-report-scroll"><table class="sd-report"><thead><tr>'+headers+'</tr></thead><tbody>'+"".join(rows)+'</tbody></table></div>',unsafe_allow_html=True)

def styled_tables(data):
    frame=pd.DataFrame(data)
    return frame.style.set_properties(subset=["Table"],**{"background-color":"#9a3412","color":"#ffffff","font-weight":"bold"}) if "Table" in frame.columns else frame

def details(o,total_label="Total"):
    parts=[]
    for i in o["items"]:
        parts.append(f'<div class="sd-receipt-row"><span>{html.escape(str(i["qty"]))} × {html.escape(i["name"])}</span><span>{html.escape(money(i["qty"]*i["unit_paise"]))}</span></div>')
        groups=instruction_groups(i)
        if groups:
            instructions="".join(f'<div>{qty} portion(s): {html.escape(note)}</div>' for qty,note in groups)
            parts.append('<div class="sd-preferences"><strong>Special cooking instructions</strong>'+instructions+'</div>')
    rows="".join(parts)
    st.markdown(f'<div class="sd-receipt">{rows}<div class="sd-receipt-total"><span>{html.escape(total_label)}</span><span>{html.escape(money(o["total_paise"]))}</span></div></div>',unsafe_allow_html=True)

def status_text(o):
    if o.get("order_type")=="TAKEAWAY":
        return {"READY":"Ready for collection","SERVED":"Collected"}.get(o["status"],o["status"].title())
    return o["status"].title()

def channel_name(kind):
    return "Takeaway" if kind=="TAKEAWAY" else "Dine-in"

def revenue_channels(orders):
    totals=st.columns(2)
    for col,kind,tone in zip(totals,("DINE_IN","TAKEAWAY"),("blue","amber")):
        subset=[o for o in orders if o["order_type"]==kind]
        kpi(col,channel_name(kind)+" · "+str(len(subset))+" paid order(s)",money(sum(o["total_paise"] for o in subset)),tone)

def install_checkout_guard():
    # Capture taps in the browser before the Streamlit round trip.
    component_html("""
    <script>
    const doc = parent.document;
    if (!doc.smartDineCheckoutGuard) {
        doc.smartDineCheckoutGuard = true;
        const locked = new WeakSet();
        doc.addEventListener("click", (event) => {
            const button = event.target.closest("button");
            const group = button?.closest('[class*="st-key-checkout_tap_"]');
            if (!group) return;
            if (locked.has(group)) {
                event.preventDefault();
                event.stopImmediatePropagation();
                return;
            }
            locked.add(group);
            queueMicrotask(() => {
                for (const control of group.querySelectorAll("button")) {
                    control.disabled = true;
                }
            });
        }, true);
    }
    </script>
    """,height=0)


def queue_payment(k,action):
    st.session_state.setdefault("payment_action",(k,action))


def track(k, *, inline=False, show_return=True):
    try:
        initial=db.order(k)
    except Exception as exc:
        fail(exc); st.button("Retry order"); return

    if inline and initial and initial["payment_status"]=="PAID":
        # Another browser may have completed this checkout while its dialog was open.
        st.rerun()
        return

    def panel():
        try:
            # Every timed refresh reads the latest persisted kitchen state.
            o=db.order(k) if initial and (initial["payment_status"]=="PAID" or initial.get("group_id")) else initial
        except Exception as exc:
            fail(exc)
            st.caption("Reconnecting to live order status. Keep this page open.")
            return
        if not o:
            st.error("Invalid or expired order link.")
            return
        if o["status"]=="CANCELLED":
            st.info("This order was cancelled. No payment is due.")
            if show_return:
                st.link_button("Return to table menu",base+"?"+urlencode({"table":o["table_token"]}),use_container_width=True)
            return
        action=st.session_state.get("payment_action")
        busy=bool(action and action[0]==k)
        takeaway=o["order_type"]=="TAKEAWAY"
        if takeaway and o["payment_status"]!="PAID":
            st.markdown('<div class="sd-takeaway">🛍️ TAKEAWAY · Pickup at the counter</div>',unsafe_allow_html=True)
        else: order_badge(o)
        st.subheader(f'Order #{o["id"][:8].upper()}')
        if takeaway and o["payment_status"]=="PAID":
            st.info(f'Your collection token: **{o["collection_token"]}**. Show it at the pickup counter.')
        if o.get("group_id") and o["payment_status"]!="PAID":
            # A dine-in ticket is already submitted to the kitchen, not an
            # unsubmitted checkout. Never show individual payment actions.
            st.info("Pay after dining using the consolidated group bill.")
            status_badge(o["status"])
            step=STAGES.index(o["status"])
            st.progress((step+1)/4,text=f'Current status: {status_text(o)}')
            details(o,"Order total")
            st.caption("Live kitchen status · refreshes every 5 seconds while this page is open.")
            st.link_button("Return to table menu",base+"?"+urlencode({"table":o["table_token"]}),use_container_width=True)
            service_bell_ui(o["table_token"])
            return
        st.caption("Simulated payment · No money collected through Razorpay")
        if o["payment_status"]!="PAID":
            attempt=st.session_state.get("payment_attempt",0)
            error=st.session_state.pop("payment_error",None)
            if error and error[0]==k:
                st.error(error[1])
            if takeaway and not busy and not o.get("checkout_closed"):
                st.caption("You can also pay at the counter and ask staff to record the demo payment.")
                if st.button("Check counter payment",key="counter_refresh_"+k): st.rerun()
            if busy:
                st.info("Processing your request…")
            elif st.session_state.get("cancelled_payment")==k:
                st.warning("Payment cancelled. Your order total is saved and you can retry.")
            elif o["payment_status"]=="FAILED":
                st.warning("Test payment failed. Your order total is saved and you can retry.")
            else:
                st.info("Ready for test payment.")
            details(o)
            if o.get("checkout_closed"):
                st.info("This checkout was closed. Return to the table menu to order.")
            else:
                with st.container(key=f"checkout_tap_payment_{k}_{attempt}"):
                    st.button("Simulate payment success",key=f"pay_{k}_{attempt}",disabled=busy,use_container_width=True,type="primary",on_click=queue_payment,args=(k,"success"))
                    a,b=st.columns(2)
                    a.button("Simulate payment failure",key=f"fail_{k}_{attempt}",disabled=busy,use_container_width=True,on_click=queue_payment,args=(k,"failure"))
                    b.button("Cancel payment",key=f"cancel_{k}_{attempt}",disabled=busy,use_container_width=True,on_click=queue_payment,args=(k,"cancel"))
            if busy:
                try:
                    # Cancelling leaves the order pending; it is not a failed payment.
                    if action[1]!="cancel":
                        db.simulate_payment(k,action[1]=="success")
                except Exception as exc:
                    message=str(exc) if isinstance(exc,RuleError) else "Could not confirm the result. Check the order status or retry this payment."
                    st.session_state.payment_error=(k,message)
                else:
                    st.session_state.cancelled_payment=k if action[1]=="cancel" else None
                finally:
                    st.session_state.pop("payment_action",None)
                st.session_state.payment_attempt=attempt+1
                st.rerun()
        else:
            st.success("Test payment confirmed · Sent to kitchen")
            st.markdown(f'**Paid total: {money(o["total_paise"])}**')
            if o["status"]=="READY":
                ready_title="Ready for collection!" if takeaway else "Ready to be served!"
                ready_detail="Please collect your order at the counter." if takeaway else "Your food is ready. Enjoy your meal!"
                st.markdown(
                    '<div class="ready-alert" role="status">' 
                    '<span class="ready-light" aria-hidden="true"></span>'
                    f'<div><strong>{ready_title}</strong>'
                    f'<small>{ready_detail}</small></div></div>',
                    unsafe_allow_html=True,
                )
            step=STAGES.index(o["status"])
            st.progress((step+1)/4,text=f'Current status: {status_text(o)}')
            for idx,label in enumerate(("Order received","Preparing your food","Ready for collection" if takeaway else "Ready to serve","Collected" if takeaway else "Served")):
                st.write(("✅" if idx<=step else "○")+"  "+label)
            with st.expander("Receipt · simulated payment",expanded=True):
                details(o)
                st.caption("Test reference: "+o["payment_ref"])
                st.download_button("Download PDF test receipt",receipt_pdf(o,(db.branding(o["restaurant_id"]) or {"name":"Smart Dine"})["name"]),file_name=f'receipt-{o["id"][:8]}.pdf',mime="application/pdf",key="customer_pdf_"+o["id"])
            if not inline:
                st.caption("Live kitchen status · refreshes every 5 seconds while this page is open.")
            st.caption("Bookmark this page or use the private tracking link below. Do not share it publicly.")
            st.link_button("Private order tracking link",base+"?"+urlencode({"order":k}))
            if not takeaway:
                service_bell_ui(o["table_token"])
        if not inline and show_return and st.query_params.get("table"):
            st.link_button("Return to menu",base+"?"+urlencode({"table":st.query_params["table"]}))
    if inline:
        # Only unpaid checkouts use the dialog; paid orders use the
        # independent auto-refreshing page fragment.
        panel()
    else:
        st.fragment(panel,run_every="5s" if initial and (initial["payment_status"]=="PAID" or initial.get("group_id")) else None)()

# Illustrative demo food photos; the restaurant should replace these with its own
# actual plating photos before a live customer launch.
DEMO_PHOTOS = {
    "paneer tikka": ("Paneer_Tikka.jpg", "Charles Haynes", "by-sa/2.0"),
    "crispy gobi": ("Gobi_65_(cauliflower_fry).jpg", "Alvinjesusyouth", "by-sa/4.0"),
    "kerala chicken curry": ("Malabari_Chicken_Curry.jpg", "KoyeliC", "by-sa/4.0"),
    "malabar biryani": ("Malabar_Chicken_Biryani_Kerala_Style.jpg", "Nita Abbey", "by-sa/4.0"),
    "veg fried rice": ("Kerala_vegetable_fried_rice.jpg", "Ganesh Mohan T", "by-sa/4.0"),
    "appam": ("Kerala_Appam.jpg", "Hshaji07", "by-sa/4.0"),
    "fresh lime soda": ("Lemon_lime_soda.jpg", "Corn cheese", "by-sa/4.0"),
    "chocolate brownie": ("Chocolate_brownie.jpg", "Kumano3", None),
}

def photo(m):
    thumb=menu_thumbnail(m.get("image_b64"))
    if thumb:
        st.markdown(f'<img class="dish-photo" src="data:image/jpeg;base64,{html.escape(thumb,quote=True)}" alt="{html.escape(m["name"],quote=True)}" loading="lazy">',unsafe_allow_html=True)
        return
    p=DEMO_PHOTOS.get(m["name"].strip().lower())
    if p:
        filename=p[0]
        digest=hashlib.md5(filename.encode(),usedforsecurity=False).hexdigest()
        encoded=quote(filename)
        # Wikimedia thumbnail links keep the mobile menu lightweight.
        url=f"https://upload.wikimedia.org/wikipedia/commons/thumb/{digest[0]}/{digest[:2]}/{encoded}/250px-{encoded}"
        st.markdown(f'<img class="dish-photo" src="{url}" alt="Illustrative photo of {html.escape(m["name"],quote=True)}" loading="lazy">',unsafe_allow_html=True)
    else:
        st.markdown('<div class="dish-placeholder">🍽️</div>',unsafe_allow_html=True)

def food_photo_credits():
    with st.expander("Illustrative food photo credits"):
        for filename,author,license_id in DEMO_PHOTOS.values():
            license_text=(f"[CC {license_id.upper()}](https://creativecommons.org/licenses/{license_id}/)" if license_id else "Public domain")
            st.markdown(f'[{filename.replace("_"," ")}](https://commons.wikimedia.org/wiki/File:{quote(filename)}) — {author} · {license_text} · resized for display.')

def set_quantity(item_id, key):
    qty=int(st.session_state[key])
    if qty:
        st.session_state.cart[item_id]=qty
    else:
        st.session_state.cart.pop(item_id,None)
        st.session_state.get("instructions",{}).pop(item_id,None)

def service_bell_ui(tkn):
    key="service_request_"+tkn
    try:
        request=db.service_status(tkn,st.session_state.get(key))
        with st.container(border=True):
            st.markdown("**🔔 Need assistance?**")
            if request and request["status"]!="RESOLVED":
                st.session_state[key]=request["id"]
                if request["status"]=="ACKNOWLEDGED":
                    st.success("Staff acknowledged your request: "+request["reason"])
                else: st.warning("Staff have been called: "+request["reason"])
                st.caption("Please wait; there is no need to send another request.")
            else:
                if request: st.success("Your assistance request was completed.")
                reason=st.selectbox("How can we help?",SERVICE_REASONS,key="service_reason_"+tkn)
                if st.button("🔔 Call restaurant staff",key="call_staff_"+tkn,use_container_width=True):
                    request=db.service_request(tkn,reason)
                    st.session_state[key]=request["id"]
                    st.rerun()
    except Exception as e: fail(e)

@st.fragment(run_every="5s")
def customer_service_bell(tkn):
    # Independent refresh keeps menu quantity and preference inputs untouched.
    service_bell_ui(tkn)

def cart_preferences(item_id,quantity,locked):
    """Store preferences separately from quantity widgets and allow per-portion customization."""
    saved=st.session_state.instructions
    old=saved.get(item_id,[])
    values=(old+[""]*quantity)[:quantity]
    key="pref_"+st.session_state.checkout_request+"_"+item_id
    if quantity>1:
        st.session_state.setdefault(key+"_split",len(set(values))>1)
        split=st.checkbox("Different instructions for each portion",key=key+"_split",disabled=locked)
    else: split=False
    if split:
        new=[]
        for n,note in enumerate(values):
            field=key+"_"+str(n)
            st.session_state.setdefault(field,note)
            new.append(st.text_input(f"Portion {n+1} · optional",max_chars=MAX_INSTRUCTION,
                                     key=field,disabled=locked,placeholder="e.g. Mild, dry, no sugar"))
        values=new
    else:
        field=key+"_all"
        st.session_state.setdefault(field,values[0] if values else "")
        note=st.text_input("Special cooking instructions (optional)",key=field,max_chars=MAX_INSTRUCTION,
                           disabled=locked,placeholder="e.g. Extra spicy, gravy, no sugar")
        values=[note]*quantity
    saved[item_id]=values

@st.fragment(run_every="5s")
def previous_orders_live():
    if st.session_state.orders:
        st.subheader("Your previous orders in this session")
        for k in dict.fromkeys(st.session_state.orders):
            try: o=db.order(k)
            except Exception as exc:
                fail(exc)
                continue
            if o:
                ref=(o.get("collection_token") if o["payment_status"]=="PAID" else None) or "#"+o["id"][:8].upper()
                if st.button(f'{ref} · {status_text(o)}',key="previous_"+k):
                    st.query_params["order"]=k
                    st.rerun()

def customer(t):
    takeaway=t.get("order_type")=="TAKEAWAY"
    hero("Discover your next favourite.", "Order for collection" if takeaway else "Fresh flavours · order right from your table",t["restaurant_id"])
    notice()
    if not takeaway:
        group_prefix="group_"+t["id"]
        if st.session_state.get(group_prefix+"_code") and st.session_state.get(group_prefix+"_onboarding")!="family":
            customer_service_bell(t["token"])
        customer_group(db,t,photo,food_photo_credits)
        return
    install_checkout_guard()
    if takeaway:
        st.markdown('<div class="sd-takeaway">🛍️ TAKEAWAY · Pickup at the counter</div>',unsafe_allow_html=True)
        st.caption("Receive a unique collection token after test payment.")
    else:
        st.markdown(f'<div class="table-badge">📍 {html.escape(t["label"])}</div>',unsafe_allow_html=True)
        st.caption("Please confirm this is your table before placing an order.")
    tkn=t["token"]
    if st.session_state.get("table_token")!=tkn:
        st.session_state.update(table_token=tkn,visit=ident(),cart={},instructions={},party=1,orders=[],checkout_request=ident())
        for key in ("active_checkout","checkout_queued","payment_action","checkout_menu_ids","checkout_snapshot","tracking_party"):
            st.session_state.pop(key,None)
    st.session_state.setdefault("instructions",{})
    active=st.session_state.get("active_checkout")
    selected=st.query_params.get("order") or active
    current=None
    if selected:
        try: current=db.order(selected)
        except Exception as exc:
            fail(exc)
            st.button("Retry order")
            return
        if not current or current["table_id"]!=t["id"]:
            st.query_params.pop("order",None)
            st.session_state.pop("active_checkout",None)
            st.rerun()
        if current["payment_status"]=="PAID" and active==selected and st.session_state.get("cleared_checkout")!=selected:
            st.session_state.cart={}
            st.session_state.instructions={}
            st.session_state.cleared_checkout=selected
            for key in list(st.session_state):
                if key.startswith("qty_"+tkn+"_"): del st.session_state[key]
    # Paid customers must leave the payment dialog. Streamlit dialogs do not
    # have an interval refresh, so display the live tracking fragment directly.
    if current and current["payment_status"]=="PAID":
        if not takeaway:
            st.session_state.setdefault("tracking_party",current["party_size"] if active==selected else st.session_state.get("party",current["party_size"]))
        st.subheader("Your live order status")
        track(selected,show_return=False)
        if st.button("Start another order" if active==selected else "Return to menu",type="primary",use_container_width=True,key="return_from_paid_"+selected):
            if active==selected:
                st.session_state.pop("active_checkout",None)
                st.session_state.checkout_request=ident()
                if takeaway: st.session_state.visit=ident()
            if not takeaway:
                st.session_state.party=st.session_state.pop("tracking_party",current["party_size"])
            st.query_params.pop("order",None)
            st.rerun()
        return
    pending=bool(current and current["payment_status"]!="PAID")
    queued=st.session_state.get("checkout_queued",False)
    checkout_snapshot=st.session_state.get("checkout_snapshot")
    locked=bool(current or queued or checkout_snapshot)

    # No timed refresh while guests are typing or choosing quantities.
    # Every user interaction reruns this page and fetches current stock.
    try:
        items=db.menu(t["restaurant_id"],not locked)
    except Exception as exc:
        fail(exc)
        st.button("Retry menu")
        return
    cart=st.session_state.cart
    lookup={m["id"]:m for m in items}
    unavailable=[] if locked else [k for k,v in cart.items() if k not in lookup or v>lookup[k]["stock"]]
    for k in unavailable:
        if k in lookup: cart[k]=min(cart[k],lookup[k]["stock"])
        else: cart.pop(k,None); st.session_state.instructions.pop(k,None)
        st.session_state.pop("qty_"+tkn+"_"+k,None)
    if unavailable: st.warning("Availability changed. Please review your updated cart.")
    top=st.columns(2)
    kpi(top[0],"Items in your cart",sum(cart.values()),"blue")
    kpi(top[1],"Current total",money(current["total_paise"] if current else sum(q*lookup[k]["price_paise"] for k,q in cart.items() if k in lookup)),"teal")
    if not takeaway:
        st.number_input("Guests in your party",1,30,key="party",disabled=locked)
        if not current and not queued:
            customer_service_bell(tkn)
    st.button("Refresh availability",key="refresh_"+tkn)
    st.caption("Availability is checked again at checkout and test payment. Uploaded restaurant photos are shown when available.")
    if not locked:
        st.session_state.checkout_menu_ids={m["id"] for m in items}
    visible=filtered_menu([m for m in items if m["id"] in st.session_state.get("checkout_menu_ids",lookup)],"takeaway_"+tkn)
    if not items: st.info("The restaurant has no available dishes right now.")
    elif not visible: st.info("No dishes match your search.")
    visible=menu_page(visible,"takeaway_"+tkn)
    images=db.menu_photos(t["restaurant_id"],[m["id"] for m in visible])
    visible=[dict(m,image_b64=images.get(m["id"])) for m in visible]
    last=None
    for m in visible:
        if last!=m["category"]:
            last=m["category"];st.markdown("### "+last)
        with st.container(border=True):
            info,picture=st.columns([2,1])
            with info: dish_details(m)
            with picture:
                photo(m)
                key="qty_"+tkn+"_"+m["id"]
                st.session_state[key]=cart.get(m["id"],0)
                st.number_input("Quantity · "+m["name"],min_value=0,max_value=min(max(m["stock"],cart.get(m["id"],0)),100),step=1,key=key,disabled=locked,on_change=set_quantity,args=(m["id"],key),label_visibility="collapsed")
                if not cart.get(m["id"]) and not locked:
                    st.button("ADD +",key="add_"+tkn+"_"+m["id"],use_container_width=True,on_click=lambda mid=m["id"]: st.session_state.cart.update({mid:1}))
    if current:
        @st.dialog("Your order and test payment",dismissible=False)
        def payment_dialog():
            track(selected,inline=True)
            if pending and (not active or active==selected) and st.button("Edit cart",disabled=bool(st.session_state.get("payment_action"))):
                try:
                    db.abandon_checkout(selected)
                except Exception as exc:
                    fail(exc)
                else:
                    st.session_state.cart={i["item_id"]:i["qty"] for i in current["items"]}
                    st.session_state.instructions={i["item_id"]:i.get("instructions",[""]*i["qty"]) for i in current["items"]}
                    st.session_state.pop("active_checkout",None)
                    st.session_state.checkout_request=ident()
                    st.query_params.pop("order",None)
                    st.rerun()

        payment_dialog()
        return

    if not locked: recommendations(items,cart,"takeaway_"+tkn,lambda mid:st.session_state.cart.update({mid:1}))
    st.subheader("🛒 Your order")
    total=0
    if not cart: st.info("Choose a quantity on any dish to add it to your cart.")
    for k,q in cart.items():
        m=lookup[k]; total+=q*m["price_paise"]
        st.write(f'{q} × {m["name"]} · {money(q*m["price_paise"])}')
        cart_preferences(k,q,locked)
    if cart:
        st.caption("For food allergies, please confirm directly with restaurant staff before ordering.")
    kpi(st,"Total",money(total),"teal")
    attempt=st.session_state.get("checkout_attempt",0)
    with st.container(key=f"checkout_tap_continue_{attempt}"):
        checkout_error=st.session_state.pop("checkout_error",None)
        if checkout_error:
            st.error(checkout_error)
        st.button("Retry checkout" if checkout_snapshot and not queued else "Continue to test payment",
                  type="primary",key=f"continue_{st.session_state.checkout_request}_{attempt}",
                  disabled=not cart or queued,use_container_width=True,
                  on_click=lambda: st.session_state.update(checkout_queued=True))
    if queued:
        @st.dialog("Your order and test payment",dismissible=False)
        def preparation_dialog():
            kpi(st,"Total",money(total),"teal")
            st.info("Preparing your test payment…")
        preparation_dialog()
        snapshot=st.session_state.setdefault("checkout_snapshot",(dict(cart),1 if takeaway else int(st.session_state.party),{k:list(st.session_state.instructions.get(k,[""]*q)) for k,q in cart.items()}))
        try:
            o=db.checkout(tkn,snapshot[0],st.session_state.visit,snapshot[1],st.session_state.checkout_request,instructions=snapshot[2])
        except RuleError as exc:
            st.session_state.checkout_error=str(exc)
            st.session_state.pop("checkout_snapshot",None)
            st.session_state.checkout_request=ident()
        except Exception:
            st.session_state.checkout_error="Could not confirm checkout. Retry to continue with this same order."
        else:
            st.session_state.pop("checkout_snapshot",None)
            st.session_state.orders.append(o["tracking_token"])
            st.session_state.active_checkout=o["tracking_token"]
            st.query_params["order"]=o["tracking_token"]
        finally:
            st.session_state.pop("checkout_queued",None)
        st.session_state.checkout_attempt=attempt+1
        st.rerun()
    previous_orders_live()
    if not cart and st.button("Start a new pickup order" if takeaway else "Start a new dining visit"):
        st.session_state.visit=ident(); st.session_state.orders=[]; st.rerun()
    food_photo_credits()

def client_source():
    try: return st.context.ip_address or "unknown"
    except Exception: return "unknown"

def staff_login():
    session=st.session_state.get("staff_session")
    try: actor=db.authorize(rid,session) if session else None
    except RuleError:
        st.session_state.pop("staff_session",None)
        actor=None
    if not actor:
        st.session_state.pop("role",None)
        for key in ("ai_chat","ai_evidence","ai_scope"): st.session_state.pop(key,None)
        st.markdown(login_styles(), unsafe_allow_html=True)
        with st.container(key="sd_staff_login"):
            brand=db.branding(rid) or {"name":rname,"tagline":"","logo_b64":""}
            st.markdown(login_header(brand), unsafe_allow_html=True)
            notice()
            with st.form("staff_login"):
                username=st.text_input("Username",placeholder="Enter your individual username")
                password=st.text_input("Password",type="password",placeholder="Enter your password")
                recovery=st.text_input("Owner recovery code (only if locked out)",type="password") if cfg("OWNER_RECOVERY_CODE") else ""
                ok=st.form_submit_button("Sign in",type="primary",use_container_width=True)
            if ok:
                session=db.run_with_retry(db.login,rid,username,password,client_source(),recovery,cfg("OWNER_RECOVERY_CODE"))
                if session:
                    st.session_state.staff_session=session
                    st.rerun()
                else: st.error("Incorrect credentials or too many attempts. Try again later.")
            if demo:
                st.caption("Demo accounts: owner / owner-demo · kitchen / kitchen-demo · billing / billing-demo")
                tables=db.tables(rid)
                if tables:
                    st.link_button("Explore demo customer menu",base+"?"+urlencode({"table":tables[0]["token"]}))
            st.markdown(login_features(), unsafe_allow_html=True)
        st.stop()
    st.session_state.role=actor["role_name"]
    st.session_state.staff_permissions=actor["permissions"]
    st.sidebar.caption("SIGNED IN AS "+actor["display_name"]+" · "+actor["role_name"])
    if st.sidebar.button("Sign out"):
        db.logout(rid,session)
        for key in ("staff_session","role","staff_permissions","staff_workspace","staff_workspace_next","ai_chat","ai_evidence","ai_scope","ai_consent"): st.session_state.pop(key,None)
        st.rerun()
    plan=db.subscription(rid,session)["plan"]
    st.sidebar.caption("Plan: "+("AI Pro" if plan=="AI_PRO" else "Pro"))
    pages=[p for p in PAGES if set(workspace_permissions(p)).intersection(actor["permissions"]) and (p!="AI Copilot" or plan=="AI_PRO")]
    if not pages:
        st.warning("No workspace assigned. Contact your owner.");st.stop()
    next_page=st.session_state.pop("staff_workspace_next",None)
    if next_page in pages: st.session_state["staff_workspace"]=next_page
    if st.session_state.get("staff_workspace") not in pages: st.session_state["staff_workspace"]=pages[0]
    page=st.sidebar.radio("Workspace",pages,key="staff_workspace")
    if st.session_state.get("v3_last_workspace")!=(session,page):
        db.record_workspace(rid,session,page)
        st.session_state.v3_last_workspace=(session,page)
    if page in WORKSPACES:
        brand=db.branding(rid) or {"name":rname}
        st.markdown(workspace_styles(),unsafe_allow_html=True)
        st.markdown(workspace_header(page,brand),unsafe_allow_html=True)
        notice()
    elif page not in ("Overview","AI Copilot"):
        hero("Restaurant command centre.","Operations, insights and service in sync.")
        notice()
    return page

@st.fragment(run_every="5s")
def overview():
    st.markdown(dashboard_styles(),unsafe_allow_html=True)
    with st.container(key="sd_performance"):
        brand=db.branding(rid) or {"name":rname,"logo_b64":""}
        st.markdown(performance_header(brand),unsafe_allow_html=True)
        notice()
        d=st.date_input("Business date (India)",date.fromisoformat(today()),key="report_date").isoformat()
        s=db.stats(rid,d)
        st.markdown(performance_cards(s,money),unsafe_allow_html=True)
        st.caption("Paid orders and estimated guests are based on collections for the selected date · refreshed every 5 seconds")
    st.markdown(section_header("Live dining and payment activity","Outstanding orders are current across business dates; cancelled totals are for the selected date."),unsafe_allow_html=True)
    payment_dashboard(db,rid,d)
    pending,cancelled=s["pending_records"],s["cancelled_records"]
    cols=st.columns(3)
    cols[0].metric("Collected (selected date)",money(s["revenue"]))
    cols[1].metric("Outstanding group bills (live)",money(s["pending_total"]))
    cols[2].metric("Cancelled (not charged)",money(s["cancelled_total"]))
    st.caption(f'{len(pending)} outstanding ticket(s) across {s["pending_groups"]} group(s) · {len(cancelled)} cancelled ticket(s) on {d}')
    if pending:
        report_table([{"Table":o["label"],"Group":o["group_id"][:8].upper(),"Order":f'Order {o["order_number"]} · #{o["id"][:8].upper()}',"Items":", ".join(f'{i["qty"]} × {i["name"]}' for i in o["items"]),"Kitchen":o["status"].title(),"Payment":"Bill requested" if o["bill_status"]=="BILL_REQUESTED" else "Pay after dining","Outstanding":money(o["total_paise"])} for o in pending])
    else: st.info("No outstanding dining orders.")
    if cancelled:
        with st.expander("Cancelled orders · audit history"):
            report_table([{"Table":o["label"],"Group":o["group_id"][:8].upper(),"Order":f'Order {o["order_number"]} · #{o["id"][:8].upper()}',"Items":", ".join(f'{i["qty"]} × {i["name"]}' for i in o["items"]),"Removed from bill":money(o["total_paise"])} for o in cancelled])
    with st.container(key="sd_feature_shortcuts"):
        st.markdown(section_header("Smarter service. Simplified operations."),unsafe_allow_html=True)
        available_features=[f for f in FEATURES if set(workspace_permissions(f[2])).intersection(st.session_state.staff_permissions)]
        for col,(title,description,target,photo) in zip(st.columns(3),available_features):
            with col:
                st.markdown(feature_card(title,description,photo),unsafe_allow_html=True)
                if st.button("Open "+title,key="feature_"+photo,use_container_width=True):
                    st.session_state["staff_workspace_next"]=target
                    st.rerun()
    if s["dishes"]:
        data=pd.DataFrame(sorted(s["dishes"].items(),key=lambda x:-x[1]),columns=["Dish","Quantity"])
        st.markdown(section_header("Popular dishes · paid orders"),unsafe_allow_html=True)
        st.bar_chart(data,x="Dish",y="Quantity",color="#087F70")
        report_table(data)
    else: st.info("No paid test orders for this date yet.")
    st.markdown(analytics_styles(),unsafe_allow_html=True)
    with st.container(key="sd_sales"):
        trend=db.revenue_trend(rid,d,7)
        st.markdown(analytics_header("Seven-day sales trend",f"Simulated collections · 7 days ending {d}","sales"),unsafe_allow_html=True)
        st.markdown(sales_summary(trend),unsafe_allow_html=True)
        st.altair_chart(sales_chart(trend),theme=None,use_container_width=True)
        st.caption("Gold bar: selected date · Hover over a bar for the exact daily amount")
        if not any(row["Test revenue (INR)"] for row in trend):
            st.info("No paid test sales in this period.")
        with st.expander("View exact daily sales"):
            report_table(trend)
    st.markdown(activity_styles(),unsafe_allow_html=True)
    with st.container(key="sd_order_activity"):
        records=s["records"]
        st.markdown(activity_header(d,len(records)),unsafe_allow_html=True)
        st.markdown(activity_summary(records),unsafe_allow_html=True)
        if records:
            choice=st.selectbox("Filter by order status",["All statuses",*LABELS.values()],key="activity_status")
            filtered=activity_filter(records,choice)
            if filtered:
                st.markdown(order_cards(filtered,money,status_text,channel_name),unsafe_allow_html=True)
            else: st.info("No paid orders match this status.")
            activity=[{"Table":o["label"],"Order type":channel_name(o["order_type"]),"Ordered items":", ".join(f'{i["qty"]} × {i["name"]}' for i in o["items"]),"Status":status_text(o),"Amount":money(o["total_paise"]),"Order reference":o["id"][:8].upper()} for o in records]
            st.download_button("Download daily order activity",pd.DataFrame(activity).to_csv(index=False),file_name=f"order-activity-{d}.csv",mime="text/csv")
        else: st.info("No paid orders for this date.")
    stock=db.menu(rid)
    low=sorted((m for m in stock if m["stock"]<=5),key=lambda m:m["stock"])
    with st.container(key="sd_stock"):
        st.markdown(analytics_header("Low-stock alerts","Current stock · 5 portions or fewer","stock"),unsafe_allow_html=True)
        st.markdown(stock_summary(low),unsafe_allow_html=True)
        for m in low:
            st.markdown(stock_row(m),unsafe_allow_html=True)
        if not low: st.success("No low-stock alerts.")
        if set(workspace_permissions("Menu & stock")).intersection(st.session_state.staff_permissions) and st.button("Open Menu & stock",key="analytics_open_stock",use_container_width=True):
            st.session_state["staff_workspace_next"]="Menu & stock"
            st.rerun()


@st.fragment(run_every="5s")
def staff_service_panel():
    requests=db.service_queue(rid)
    pending={r["id"] for r in requests if r["status"]=="PENDING"}
    with st.container(border=True):
        st.markdown("**🔔 Service bell · "+str(len(requests))+" open request(s)**")
        st.session_state.setdefault("service_sound",st.session_state.get("service_sound_enabled",True))
        sound=st.toggle("Enable assistance buzzer",key="service_sound")
        st.session_state.service_sound_enabled=sound
        test=st.button("Test assistance buzzer",key="test_service_sound") if sound else False
        if sound:
            st.caption("Keep this staff dashboard open with sound enabled. Test the buzzer once; if the browser blocks autoplay, press Play on the alarm.")
        if sound and pending:
            st.audio(chime(service=True,repeat=True),format="audio/wav",autoplay=True,loop=True)
            st.caption("Assistance alarm repeats until every pending request is acknowledged.")
        elif sound and test:
            st.audio(chime(service=True),format="audio/wav",autoplay=True)
        if pending:
            st.error(f"🔔 {len(pending)} table(s) need assistance. Please acknowledge the red alerts below.")
        if not requests: st.caption("No open assistance requests.")
        for request in requests:
            waiting=request["status"]=="PENDING"
            cls="sd-service-alert" if waiting else "sd-service-alert ack"
            label="ASSISTANCE REQUESTED" if waiting else "ACKNOWLEDGED"
            light='<span class="sd-service-light" aria-hidden="true"></span>' if waiting else ""
            st.markdown(f'<div class="{cls}" role="status">{light}🔔 {html.escape(request["label"])} · {label}<br>{html.escape(request["reason"])}</div>',unsafe_allow_html=True)
            if st.button("Acknowledge request" if waiting else "Mark resolved",key="service_"+request["id"],type="primary"):
                try: db.advance_service(rid,request["id"],request["status"]); st.rerun()
                except Exception as e: fail(e)

@st.fragment(run_every="5s")
def service_page():
    st.markdown(section_header("Customer assistance","Live requests · Refreshes every 5 seconds"),unsafe_allow_html=True)
    requests=db.service_queue(rid)
    pending=sum(r["status"]=="PENDING" for r in requests)
    acknowledged=sum(r["status"]=="ACKNOWLEDGED" for r in requests)
    st.markdown(f'<div class="sd-assistance-summary"><div><span>Open requests</span><strong>{len(requests)}</strong></div><div><span>Awaiting assistance</span><strong>{pending}</strong></div><div><span>Acknowledged</span><strong>{acknowledged}</strong></div></div>',unsafe_allow_html=True)

@st.fragment(run_every="5s")
def kitchen():
    st.markdown(section_header("Live preparation workflow"),unsafe_allow_html=True)
    st.caption("Dine-in group orders arrive immediately; takeaway orders arrive after test payment. Auto-refresh every 5 seconds.")
    orders=db.kitchen_orders(rid)
    sound=st.toggle("Enable new-order sound",key="kitchen_sound")
    test=st.button("Test sound",key="test_sound") if sound else False
    current={o["id"] for o in orders}
    previous=st.session_state.get("kitchen_seen_"+rid)
    arrived=current-previous if previous is not None else set()
    st.session_state["kitchen_seen_"+rid]=current
    if arrived:
        st.success(f"{len(arrived)} new order(s) received.")
    if sound and (arrived or test):
        st.audio(chime(),format="audio/wav",autoplay=True)
        st.caption("If your browser blocks automatic sound, press Play. Keep this tab open.")
    st.markdown(process_steps([("New orders","Review order and dietary requirements",sum(o["status"]=="NEW" for o in orders)),("Preparing","Kitchen preparing food",sum(o["status"]=="PREPARING" for o in orders)),("Ready","Serve or hand over for pickup",sum(o["status"]=="READY" for o in orders))]),unsafe_allow_html=True)
    if not orders: st.info("No active orders. New orders will appear automatically.")
    for o in sorted(orders,key=lambda x:(x["created_at"],x.get("group_id") or x["id"],x.get("order_number",0))):
        with st.container(border=True,key="sd_kitchen_card_"+o["status"].lower()+"_"+o["id"]):
            order_badge(o)
            ticket=f"Order {o['order_number']} · " if o.get("order_number") else ""
            st.markdown(f'### {ticket}#{o["id"][:8].upper()}')
            status_badge(o["status"],o["order_type"]=="TAKEAWAY")
            if o.get("group_id") and o["payment_status"]=="PENDING":
                staff_cancel_form(db,rid,o,"kitchen")
            if o.get("group_id"):
                st.caption("Dining group #"+o["group_id"][:8].upper()+" · "+("PAID" if o["payment_status"]=="PAID" else "PAY AFTER DINING"))
            else: st.caption("PAID (TEST)")
            if o.get("allergies") or o.get("comment"):
                st.error("⚠ FOOD ALLERGY / SPECIAL REQUIREMENTS: "+", ".join(o.get("allergies",[])))
                st.write(o.get("comment",""))
                if not o["acknowledged_at"]:
                    if st.button("Acknowledge and check with guest",key="allergy_"+o["id"]):
                        try: db.acknowledge_allergy(rid,o["id"]);st.rerun()
                        except Exception as e: fail(e)
                    continue
                st.caption("Staff acknowledged; not a guarantee of allergen-free preparation.")
            details(o,"Order total")
            next_status=STAGES[STAGES.index(o["status"])+1]
            with st.container(key="kitchen_"+o["status"].lower()+"_"+o["id"]):
                if st.button({"PREPARING":"Start preparing","READY":"Mark ready","SERVED":"Mark collected" if o["order_type"]=="TAKEAWAY" else "Mark served"}[next_status],key="advance_"+o["id"]+"_"+o["status"],type="primary"):
                    try: db.advance(rid,o["id"],o["status"]);st.rerun()
                    except Exception as e: fail(e)

    group_totals=db.kitchen_group_totals(rid)
    if group_totals:
        st.markdown(section_header("Dining group totals","Separate from kitchen tickets · Includes served orders, excludes cancellations"),unsafe_allow_html=True)
        for g in group_totals:
            with st.container(border=True):
                ref=" · Family "+g["family_number"] if g.get("family_number") else ""
                st.write(f"**{g['label']} · Group #{g['id'][:8].upper()}**{ref}")
                caption="Final group bill" if g["status"]=="BILL_REQUESTED" else "Current group subtotal"
                st.write(f"{g['order_count']} order(s) · {caption}: {money(g['total_paise'])}")

@st.fragment(run_every="5s")
def billing():
    st.markdown(process_steps([("Review bill","Review group and order totals",None),("Confirm payment","Confirm demo cash or online test payment",None),("Issue receipt","Download receipt and clear seats",None)]),unsafe_allow_html=True)
    st.markdown(section_header("Billing & payment records"),unsafe_allow_html=True)
    day=st.date_input("Business date (India)",date.fromisoformat(today()),key="bill_date").isoformat()
    staff_bills(db,rid,day)
    takeaway_collections(db,rid)
    snapshot=db.stats(rid,day)
    orders=snapshot["records"]
    cols=st.columns(3)
    cols[0].metric("Total simulated collections",money(snapshot["revenue"]))
    cols[1].metric("Outstanding group bills (live)",money(snapshot["pending_total"]))
    cols[2].metric("Cancelled (not charged)",money(snapshot["cancelled_total"]))
    st.caption("Collections and cancellations: selected date. Outstanding: all currently open unpaid groups.")
    revenue_channels(orders)
    payment_dashboard(db,rid,day)
    if not orders: st.info("No paid test receipts yet.")
    else:
        st.markdown(section_header("Table-wise and takeaway daily collections"),unsafe_allow_html=True)
        totals=db.table_totals(rid,day)
        table_data=pd.DataFrame([{"Table":x["table"],"Order type":channel_name(x["order_type"]),"Paid orders":x["orders"],"Items":x["items"],"Test collections (INR)":x["total_paise"]/100} for x in totals])
        report_table(table_data)
        st.download_button("Download daily table summary",table_data.to_csv(index=False),file_name=f"table-collections-{day}.csv",mime="text/csv")
        st.markdown(section_header("Individual order receipts"),unsafe_allow_html=True)
    restaurant_name=(db.branding(rid) or {"name":rname})["name"]
    st.write(restaurant_name)
    grouped_visits={g["id"] for g in db.staff_groups(rid,day)}
    for o in orders:
        if o["visit_id"] in grouped_visits: continue
        with st.container(key="billing_order_"+o["id"]):
            with st.expander(f'{o["label"]} · #{o["id"][:8].upper()} · {money(o["total_paise"])}'):
                order_badge(o)
                st.markdown(f'<div class="sd-order-head">Order #{html.escape(o["id"][:8].upper())} · PAID (TEST)</div>',unsafe_allow_html=True)
                details(o)
                st.caption("PAID (TEST) · "+o["payment_ref"])
                receipt="AIOLUTION SMART DINE — TEST RECEIPT\n"+restaurant_name+"\n"+o["label"]+"\n"+"\n".join(f'{i["qty"]} x {i["name"]} @ {money(i["unit_paise"])}'+ "".join(f"\n  Preference ({qty} portion(s)): {note}" for qty,note in instruction_groups(i)) for i in o["items"])+"\nTotal "+money(o["total_paise"])+"\nSIMULATION — NOT A TAX INVOICE"
                st.download_button("Download test receipt",receipt,file_name=f'receipt-{o["id"][:8]}.txt',key="receipt_"+o["id"])
                st.download_button("Download PDF test receipt",receipt_pdf(o,restaurant_name),file_name=f'receipt-{o["id"][:8]}.pdf',mime="application/pdf",key="pdf_"+o["id"])


def inventory():
    if "menu" not in st.session_state.staff_permissions:
        items=db.menu(rid)
        st.subheader("Stock quantities")
        st.markdown(stock_totals(items),unsafe_allow_html=True)
        stock_editor(items)
        return
    st.markdown(section_header("Menu & Inventory","Add or edit menu items, prices and photos"),unsafe_allow_html=True)
    if st.session_state.pop("inventory_saved",False): st.success("Dish saved successfully.")
    st.caption("Stock at zero is automatically hidden from the customer menu. Changes apply to future orders.")
    categories=categories_ui(db,rid)
    st.divider()
    items=db.menu(rid)
    st.markdown(stock_totals(items),unsafe_allow_html=True)
    chosen=st.selectbox("Select a dish to edit",["new"]+[m["id"] for m in items],format_func=lambda x:"＋ Add a new dish" if x=="new" else next(m["name"]+" · "+str(m["stock"])+" in stock" for m in items if m["id"]==x))
    m=next((m for m in items if m["id"]==chosen),None)
    if m:
        m=dict(m,image_b64=db.menu_photos(rid,[m["id"]]).get(m["id"]))
    if not categories:
        st.info("Create a menu category first.");return
    with st.form("item_"+chosen,clear_on_submit=True):
        if m: st.info(f'Current stock: {m["stock"]} portions')
        name=st.text_input("Dish name",m["name"] if m else "")
        cats=[x["name"] for x in categories]
        cat=st.selectbox("Category",cats,index=cats.index(m["category"]) if m and m["category"] in cats else 0)
        diet=st.selectbox("Dietary type",list(DIETS),index=list(DIETS).index(m.get("diet","UNSPECIFIED")) if m else 0,format_func=lambda k:DIETS[k])
        featured=st.checkbox("Restaurant recommended",value=bool(m.get("featured",0)) if m else False)
        pair_options={x["id"]:x["name"] for x in items if x["id"]!=chosen}
        recommend_ids=st.multiselect("Recommend alongside this dish",list(pair_options),default=[x for x in (m or {}).get("recommend_ids",[]) if x in pair_options],format_func=lambda x:pair_options[x],max_selections=6)
        desc=st.text_area("Description",m["description"] if m else "")
        p=st.number_input("Price (₹)",min_value=0.0,value=m["price_paise"]/100 if m else 0.0,step=1.0)
        stock=st.number_input("Stock adjustment (+ add / − remove)" if m else "Initial stock",min_value=-100000 if m else 0,max_value=100000,value=0,step=1)
        active=st.checkbox("Visible when in stock",value=bool(m["active"]) if m else True)
        if m and m.get("image_b64"):
            st.image(base64.b64decode(m["image_b64"]),width=180,caption="Current uploaded photo")
        upload=st.file_uploader("Upload or replace dish photo (optional, max 5 MB)",type=["jpg","jpeg","png","webp"],key="photo_"+chosen)
        remove=st.checkbox("Remove uploaded photo",disabled=not bool(m and m.get("image_b64")),key="remove_photo_"+chosen)
        if st.form_submit_button("Save dish",type="primary"):
            try:
                if upload and remove:
                    raise RuleError("Choose either replacement or removal, not both.")
                image=encode_image(upload.getvalue()) if upload else ("" if remove else None)
                db.save_item(rid,name,cat,desc,int((Decimal(str(p))*100).quantize(Decimal("1"),rounding=ROUND_HALF_UP)),int(stock),m["id"] if m else None,active,photo_b64=image,diet=diet,featured=featured,recommend_ids=recommend_ids)
                st.session_state["inventory_saved"]=True
                st.rerun()
            except Exception as e: fail(e)
    stock_editor(items)

def stock_editor(items):
    st.markdown(section_header("Quick Stock Editor","Set exact portions available"),unsafe_allow_html=True)
    st.caption("Set the exact available quantity for an existing dish. This does not change its price, description or photo.")
    if st.session_state.pop("stock_saved",False): st.success("Stock quantity updated successfully.")
    if items:
        stock_choices={i["id"]:i for i in items}
        item_id=st.selectbox("Dish to update",list(stock_choices),format_func=lambda k:stock_choices[k]["name"]+" · "+str(stock_choices[k]["stock"])+" in stock",key="stock_edit_item")
        selected=stock_choices[item_id]
        with st.form("stock_edit_form_"+item_id):
            st.info(f'Current available stock: {selected["stock"]} portions')
            new_stock=st.number_input("New stock count (total portions available)",min_value=0,max_value=100000,value=int(selected["stock"]),step=1,key="stock_new_"+item_id)
            save_stock=st.form_submit_button("💾 Save stock count",type="primary")
            if save_stock:
                try:
                    db.set_stock(rid,item_id,int(new_stock),expected_stock=int(selected["stock"]))
                    st.session_state["stock_saved"]=True
                    st.rerun()
                except RuleError as e:
                    st.warning(str(e))
                except Exception as e: fail(e)
    else:
        st.info("Add a dish above to begin managing stock.")
    st.markdown(section_header("Stock overview","Current quantity and customer-menu visibility"),unsafe_allow_html=True)
    if items:
        st.markdown(inventory_table(items,money),unsafe_allow_html=True)
    else:
        st.info("No dishes yet.")


def branding_ui():
    st.markdown(section_header("Restaurant details & logo","Update what customers see on the digital menu"),unsafe_allow_html=True)
    if st.session_state.pop("branding_saved",False): st.success("Branding saved.")
    b=db.branding(rid)
    with st.container(key="sd_branding_form"):
        with st.form("branding",clear_on_submit=True):
            name=st.text_input("Restaurant display name",b["name"],max_chars=100)
            tagline=st.text_input("Tagline",b["tagline"],max_chars=160)
            if b["logo_b64"]: st.image(base64.b64decode(b["logo_b64"]),width=120,caption="Current logo")
            upload=st.file_uploader("Upload or replace restaurant logo (max 5 MB)",type=["png","jpg","jpeg","webp"])
            remove=st.checkbox("Remove logo",disabled=not bool(b["logo_b64"]))
            if st.form_submit_button("Save branding",type="primary"):
                try:
                    if upload and remove: raise RuleError("Choose either replacement or removal, not both.")
                    image=encode_image(upload.getvalue(),(400,400)) if upload else ("" if remove else None)
                    db.save_branding(rid,name,tagline,image)
                    st.session_state["branding_saved"]=True
                    st.rerun()
                except Exception as e: fail(e)


def tables_ui():
    st.markdown(process_steps([("Create table","Set table name and seat capacity",None),("Generate QR","Download the actual table-specific QR",None),("Scan & order","Guest opens the digital menu",None)]),unsafe_allow_html=True)
    st.markdown(section_header("Table QR codes"),unsafe_allow_html=True)
    st.caption("Set APP_URL to the final deployed HTTPS address before printing.")
    with st.form("new_table"):
        label=st.text_input("Table name / number")
        if st.form_submit_button("Create table"):
            if not label.strip(): st.error("Enter a table name.")
            else:
                try: db.add_table(rid,label); st.rerun()
                except Exception as e: fail(e)
    def qr_card(t,takeaway=False):
        with st.container(border=True,key="sd_qr_card_"+t["id"]):
            if takeaway:
                st.markdown('<div class="sd-takeaway">🛍️ TAKEAWAY QR</div>',unsafe_allow_html=True)
            else: table_badge(t["label"])
            url=base+"?"+urlencode({"table":t["token"]})
            qr=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,box_size=12,border=4)
            qr.add_data(url); qr.make(fit=True)
            buf=io.BytesIO(); qr.make_image(fill_color="black",back_color="white").save(buf,format="PNG")
            st.image(buf.getvalue(),width=320)
            st.markdown("**AIOLUTION SmartDine · Scan · Order · Enjoy**")
            st.caption("Display at the pickup counter." if takeaway else "Scan with your phone camera to open the customer menu.")
            st.download_button("Download QR Code",buf.getvalue(),file_name="takeaway-qr.png" if takeaway else f'table-{t["id"][:8]}.png',mime="image/png",key="qr_"+t["id"],use_container_width=True)
            st.link_button("Open Takeaway Menu" if takeaway else "Open Customer Menu",url,use_container_width=True,type="primary")
            with st.expander("Show / Copy Menu Link"):
                st.code(url,language=None)
    st.markdown(section_header("Takeaway QR","Dedicated pickup ordering"),unsafe_allow_html=True)
    try: qr_card(db.takeaway_point(rid),True)
    except Exception as e: fail(e)
    st.markdown(section_header("Dine-in table QR codes","Manage seating and scan-to-order links"),unsafe_allow_html=True)
    for t in db.tables(rid):
        seat_settings(db,rid,t)
        qr_card(t)

if st.query_params.get("table"):
    t=db.table(st.query_params["table"])
    if t: customer(t)
    else: st.error("Invalid table QR.");st.stop()
elif st.query_params.get("order"):
    o=db.order(st.query_params["order"])
    hero("Track your order.","Your food journey, live.",o["restaurant_id"] if o else rid);notice();install_checkout_guard();track(st.query_params["order"])
else:
    page=staff_login()
    ai_db=db
    db=db.staff(rid,st.session_state.staff_session)
    if "service" in st.session_state.staff_permissions: staff_service_panel()
    render={"Overview":overview,"Kitchen":kitchen,"Billing":billing,"Menu & stock":inventory,"Tables & QR":tables_ui,"Branding":branding_ui,"Service bell":service_page,"User & roles":lambda:role_users_ui(db,rid),"Audit log":lambda:audit_ui(db,rid),"AI Copilot":lambda:copilot_ui(ai_db,rid,st.session_state.staff_session,ai_enabled,cfg("OPENAI_API_KEY"),cfg("AI_MODEL","gpt-5.4-mini"))}[page]
    if page in WORKSPACES:
        with st.container(key="sd_workspace"):
            render()
    else:
        render()
st.caption("AIOLUTION Smart Dine · Created by Sunita Kumari Panicker · V3.1 AI Copilot · DEVELOPMENT DEMO")



