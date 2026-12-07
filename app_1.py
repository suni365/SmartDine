import hmac
import io
import os
from decimal import Decimal, ROUND_HALF_UP
from datetime import date
from urllib.parse import urlencode
import pandas as pd
import qrcode
import streamlit as st
from store import Store, RuleError, STAGES, ident, today

st.set_page_config(page_title="Smart Dine | AIOLUTION", page_icon="🍽️", layout="wide")
st.markdown("""<style>
.block-container {max-width:1200px;padding-top:2rem;padding-bottom:3rem}
[data-testid="stMetric"] {background:#172638;border:1px solid #284057;border-radius:16px;padding:16px}
[data-testid="stMetricLabel"] {color:#a8becb}
[data-testid="stMetricValue"] {color:#7ee9d4}
.stButton button {min-height:44px;border-radius:12px;font-weight:650}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:16px}
h1,h2,h3 {letter-spacing:-.025em}
.brand {font-weight:800;letter-spacing:.22em;font-size:.78rem;color:#7ee9d4;text-transform:uppercase}
.hero {background:linear-gradient(115deg,#172638,#153a39);border:1px solid #315354;border-radius:22px;padding:24px;margin-bottom:20px}
.hero h1 {margin:5px 0 0;font-size:2.3rem;color:#f3f7fa}
.hero p {color:#b7d5d3;margin:5px 0 0}
@media(max-width:600px){.block-container{padding:1rem}.hero{padding:16px}.hero h1{font-size:1.8rem}}
</style>""", unsafe_allow_html=True)

def cfg(k,default=""):
    try: return os.environ.get(k) or st.secrets.get(k,default)
    except Exception: return os.environ.get(k,default)

dburl=cfg("DATABASE_URL")
demo=not dburl
rid=cfg("RESTAURANT_ID","demo-restaurant")
rname=cfg("RESTAURANT_NAME","AIOLUTION Kitchen")
base=cfg("APP_URL","http://localhost:8501").rstrip("/")
payment_mode=cfg("PAYMENT_MODE","simulation" if demo else "")
creds={role:cfg(role.upper()+"_PASSWORD",role.lower()+"-demo" if demo else "") for role in ("Owner","Kitchen","Billing")}
if not demo and (payment_mode!="simulation" or any(len(p)<16 or p.startswith("REPLACE") for p in creds.values()) or len(set(creds.values()))!=3 or not base.startswith("https://") or "YOUR-APP" in base):
    st.error("Configuration incomplete. Supply three distinct staff passwords (at least 16 characters), HTTPS APP_URL and PAYMENT_MODE=simulation.")
    st.stop()

@st.cache_resource
def connect(url,restaurant,name,seed):
    d=Store(url)
    d.init(restaurant,name,seed)
    return d

def database_error_hint(exc):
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
    if isinstance(exc, ValueError):
        return "DB11 — Database configuration contains an invalid value."
    return "DB12 — Database initialization failed for another reason."

try: db=connect(dburl,rid,rname,demo or str(cfg("SEED_DEMO_DATA","false")).lower()=="true")
except Exception as exc:
    st.error("Database connection or schema setup failed.")
    st.info(database_error_hint(exc))
    st.stop()

def money(n): return f"₹{n/100:,.2f}"
def hero(title,subtitle):
    # Static strings only; database names are rendered through Streamlit, not HTML.
    st.markdown(f'<div class="hero"><div class="brand">AIOLUTION · SMART DINE</div><h1>{title}</h1><p>{subtitle}</p></div>',unsafe_allow_html=True)

def notice():
    st.caption("TEST MODE · Simulated Razorpay-style checkout. No real money is collected.")
    if demo: st.warning("Local demo storage and public demo staff passwords. Do not enter real customer or business data.")
def fail(e):
    st.error(str(e) if isinstance(e,RuleError) else "Operation could not be completed. Please retry or contact the administrator.")
def details(o):
    for i in o["items"]:
        st.write(f'{i["qty"]} × {i["name"]} — {money(i["qty"]*i["unit_paise"])}')
    st.markdown(f'**Total: {money(o["total_paise"])}**')

def track(k):
    @st.fragment(run_every="5s")
    def panel():
        o=db.order(k)
        if not o:
            st.error("Invalid or expired order link.")
            return
        st.subheader(f'Order #{o["id"][:8].upper()} · {o["label"]}')
        if o["payment_status"]!="PAID":
            st.warning("Awaiting test payment" if o["payment_status"]=="PENDING" else "Test payment failed. Kitchen has not received this order.")
            details(o)
            a,b=st.columns(2)
            if a.button("Simulate payment success",key="pay_"+k,use_container_width=True,type="primary"):
                try:
                    db.simulate_payment(k,True)
                    st.rerun()
                except Exception as e: fail(e)
            if b.button("Simulate payment failure",key="fail_"+k,use_container_width=True):
                try:
                    db.simulate_payment(k,False)
                    st.rerun()
                except Exception as e: fail(e)
        else:
            st.success("Test payment confirmed · Sent to kitchen")
            step=STAGES.index(o["status"])
            st.progress((step+1)/4,text=f'Current status: {o["status"].title()}')
            for idx,label in enumerate(("Order received","Preparing your food","Ready to serve","Served")):
                st.write(("✅" if idx<=step else "○")+"  "+label)
            with st.expander("Receipt · simulated payment",expanded=True):
                details(o)
                st.caption("Test reference: "+o["payment_ref"])
            st.caption("Status refreshes every 5 seconds while this page is open.")
            st.caption("Bookmark this page or use the private tracking link below. Do not share it publicly.")
            st.link_button("Private order tracking link",base+"?"+urlencode({"order":k}))
        st.link_button("Return to table menu",base+"?"+urlencode({"table":st.query_params.get("table","")})) if st.query_params.get("table") else None
    panel()

def customer(t):
    hero("A delicious experience.","Scan. Choose. Pay. Dine.")
    notice()
    st.subheader(t["restaurant_name"]+" · "+t["label"])
    tkn=t["token"]
    if st.session_state.get("table_token")!=tkn:
        st.session_state.update(table_token=tkn,visit=ident(),cart={},party=1,orders=[])
        st.session_state.pop("checkout_request",None)
    if st.query_params.get("order"):
        track(st.query_params["order"])
        if st.button("Start another order"):
            del st.query_params["order"]; st.rerun()
        return
    @st.fragment(run_every="5s")
    def menu_page():
        items=db.menu(t["restaurant_id"],True)
        cart=st.session_state.cart
        lookup={m["id"]:m for m in items}
        unavailable=[k for k,v in cart.items() if k not in lookup or v>lookup[k]["stock"]]
        for k in unavailable: cart.pop(k,None)
        if unavailable: st.warning("A dish in your cart has sold out or stock has changed. Please review your cart.")
        st.caption("Menu availability refreshes automatically · quantities subject to stock at payment")
        st.number_input("Guests in your party",1,30,key="party")
        cats=["All"]+sorted({i["category"] for i in items})
        cat=st.selectbox("Explore menu",cats,key="category_"+tkn)
        if not items: st.info("The restaurant has no available dishes right now.")
        for m in items:
            if cat!="All" and m["category"]!=cat: continue
            with st.container(border=True):
                a,b=st.columns([3,1])
                a.markdown("**"+m["name"]+"**")
                a.caption(m["description"])
                b.markdown("**"+money(m["price_paise"])+"**")
                q=cart.get(m["id"],0)
                left,mid,right=st.columns([1,1,1])
                if left.button("−",key="minus_"+m["id"],disabled=q==0,use_container_width=True):
                    if q>1: cart[m["id"]]=q-1
                    else: cart.pop(m["id"],None)
                    st.rerun(scope="fragment")
                mid.markdown(f"**{q} selected**")
                if right.button("+",key="plus_"+m["id"],disabled=q>=min(m["stock"],100),use_container_width=True):
                    cart[m["id"]]=q+1; st.rerun(scope="fragment")
        st.subheader("Your order")
        total=0
        for k,q in cart.items():
            m=lookup[k]; total+=q*m["price_paise"]
            st.write(f'{q} × {m["name"]} · {money(q*m["price_paise"])}')
        st.metric("Total",money(total))
        if st.button("Continue to test payment",type="primary",disabled=not cart,use_container_width=True):
            try:
                request=st.session_state.setdefault("checkout_request",ident())
                o=db.checkout(tkn,dict(cart),st.session_state.visit,int(st.session_state.party),request)
                st.session_state.orders.append(o["tracking_token"])
                st.session_state.cart={}
                st.session_state.pop("checkout_request",None)
                st.query_params["order"]=o["tracking_token"]
                st.rerun()
            except RuleError as e:
                st.session_state.pop("checkout_request",None); fail(e)
            except Exception as e: fail(e)
        if st.session_state.orders:
            st.subheader("Your previous orders in this session")
            for k in dict.fromkeys(st.session_state.orders):
                o=db.order(k)
                if o and st.button(f'#{o["id"][:8].upper()} · {o["status"]}',key="previous_"+k):
                    st.query_params["order"]=k; st.rerun()
        if not cart and st.button("Start a new dining visit"):
            st.session_state.visit=ident(); st.session_state.orders=[]; st.rerun()
    menu_page()

def staff_login():
    hero("Restaurant command centre.","Operations, insights and service in sync.")
    notice()
    if not st.session_state.get("role"):
        with st.form("staff_login"):
            role=st.selectbox("Staff role",list(creds))
            password=st.text_input("Password",type="password")
            ok=st.form_submit_button("Sign in",type="primary")
        if ok:
            if hmac.compare_digest(password.encode(),creds[role].encode()):
                st.session_state.role=role;st.rerun()
            else: st.error("Incorrect credentials.")
        if demo:
            st.caption("Local demo credentials: owner-demo / kitchen-demo / billing-demo.")
            tables=db.tables(rid)
            if tables:
                st.link_button("Explore demo customer menu",base+"?"+urlencode({"table":tables[0]["token"]}))
        st.stop()
    role=st.session_state.role
    st.sidebar.caption("SIGNED IN AS "+role.upper())
    if st.sidebar.button("Sign out"):
        del st.session_state.role;st.rerun()
    pages={"Owner":["Overview","Menu & stock","Tables & QR","Kitchen","Billing"],"Kitchen":["Kitchen"],"Billing":["Billing"]}[role]
    return st.sidebar.radio("Workspace",pages)

@st.fragment(run_every="5s")
def overview():
    st.subheader("Daily performance")
    d=st.date_input("Business date (India)",date.fromisoformat(today()),key="report_date").isoformat()
    s=db.stats(rid,d)
    cols=st.columns(2)
    cols[0].metric("Test revenue",money(s["revenue"]))
    cols[1].metric("Paid orders",s["orders"])
    cols=st.columns(2)
    cols[0].metric("Guests (estimated)",s["customers"])
    cols[1].metric("Items ordered",s["items"])
    st.caption(f'{s["visits"]} paid dining visits · Counts guests once per browser visit per day · refreshed every 5 seconds')
    if s["dishes"]:
        data=pd.DataFrame(sorted(s["dishes"].items(),key=lambda x:-x[1]),columns=["Dish","Quantity"])
        st.subheader("Popular dishes")
        st.bar_chart(data,x="Dish",y="Quantity")
        st.dataframe(data,hide_index=True,use_container_width=True)
    else: st.info("No paid test orders for this date yet.")
    st.subheader("Order activity")
    if s["records"]:
        st.dataframe([{"Order":o["id"][:8],"Table":o["label"],"Status":o["status"],"Amount":money(o["total_paise"])} for o in s["records"]],hide_index=True,use_container_width=True)
    stock=db.menu(rid)
    low=[{"Dish":m["name"],"Stock":m["stock"]} for m in stock if m["stock"]<=5]
    st.subheader("Low-stock alerts")
    if low: st.dataframe(low,hide_index=True,use_container_width=True)
    else: st.success("No low-stock alerts.")

@st.fragment(run_every="5s")
def kitchen():
    st.subheader("Kitchen live queue")
    st.caption("Only paid test orders appear here. Auto-refresh every 5 seconds.")
    orders=db.paid_orders(rid,active=True)
    c=st.columns(3)
    for col,status in zip(c,STAGES[:3]): col.metric(status.title(),sum(o["status"]==status for o in orders))
    if not orders: st.info("No active paid orders. New orders will appear automatically.")
    for o in sorted(orders,key=lambda x:x["created_at"]):
        with st.container(border=True):
            st.markdown(f'### {o["label"]} · #{o["id"][:8].upper()}')
            st.caption("PAID (TEST) · "+o["status"])
            details(o)
            next_status=STAGES[STAGES.index(o["status"])+1]
            if st.button({"PREPARING":"Start preparing","READY":"Mark ready","SERVED":"Mark served"}[next_status],key="advance_"+o["id"],type="primary"):
                try: db.advance(rid,o["id"],o["status"]);st.rerun(scope="fragment")
                except Exception as e: fail(e)

@st.fragment(run_every="5s")
def billing():
    st.subheader("Billing & payment records")
    day=st.date_input("Business date (India)",date.fromisoformat(today()),key="bill_date").isoformat()
    orders=db.paid_orders(rid,day)
    st.metric("Total simulated collections",money(sum(o["total_paise"] for o in orders)))
    if not orders: st.info("No paid test receipts yet.")
    else:
        st.markdown("### Table-wise daily collections")
        totals=db.table_totals(rid,day)
        table_data=pd.DataFrame([{"Table":x["table"],"Paid orders":x["orders"],"Items":x["items"],"Test collections (INR)":x["total_paise"]/100} for x in totals])
        st.dataframe(table_data,hide_index=True,use_container_width=True)
        st.download_button("Download daily table summary",table_data.to_csv(index=False),file_name=f"table-collections-{day}.csv",mime="text/csv")
        st.markdown("### Individual order receipts")
    for o in orders:
        with st.expander(f'{o["label"]} · #{o["id"][:8].upper()} · {money(o["total_paise"])}'):
            details(o)
            st.caption("PAID (TEST) · "+o["payment_ref"])
            receipt="AIOLUTION SMART DINE — TEST RECEIPT\n"+o["label"]+"\n"+"\n".join(f'{i["qty"]} x {i["name"]} @ {money(i["unit_paise"])}' for i in o["items"])+"\nTotal "+money(o["total_paise"])+"\nSIMULATION — NOT A TAX INVOICE"
            st.download_button("Download test receipt",receipt,file_name=f'receipt-{o["id"][:8]}.txt',key="receipt_"+o["id"])

def inventory():
    st.subheader("Menu & inventory")
    st.caption("Stock at zero is automatically hidden from the customer menu. Changes apply to future orders.")
    items=db.menu(rid)
    chosen=st.selectbox("Select a dish to edit",["new"]+[m["id"] for m in items],format_func=lambda x:"＋ Add a new dish" if x=="new" else next(m["name"]+" · "+str(m["stock"])+" in stock" for m in items if m["id"]==x))
    m=next((m for m in items if m["id"]==chosen),None)
    with st.form("item_"+chosen):
        if m: st.info(f'Current stock: {m["stock"]} portions')
        name=st.text_input("Dish name",m["name"] if m else "")
        cat=st.text_input("Category",m["category"] if m else "Mains")
        desc=st.text_area("Description",m["description"] if m else "")
        p=st.number_input("Price (₹)",min_value=0.0,value=m["price_paise"]/100 if m else 0.0,step=1.0)
        stock=st.number_input("Stock adjustment (+ add / − remove)" if m else "Initial stock",min_value=-100000 if m else 0,max_value=100000,value=0,step=1)
        active=st.checkbox("Visible when in stock",value=bool(m["active"]) if m else True)
        if st.form_submit_button("Save dish",type="primary"):
            try:
                db.save_item(rid,name,cat,desc,int((Decimal(str(p))*100).quantize(Decimal("1"),rounding=ROUND_HALF_UP)),int(stock),m["id"] if m else None,active)
                st.rerun()
            except Exception as e: fail(e)
    st.dataframe([{"Dish":i["name"],"Category":i["category"],"Price":money(i["price_paise"]),"Stock":i["stock"],"Visible":bool(i["active"] and i["stock"])} for i in items],hide_index=True,use_container_width=True)

def tables_ui():
    st.subheader("Table QR codes")
    st.caption("Set APP_URL to the final deployed HTTPS address before printing.")
    with st.form("new_table"):
        label=st.text_input("Table name / number")
        if st.form_submit_button("Create table"):
            if not label.strip(): st.error("Enter a table name.")
            else:
                try: db.add_table(rid,label); st.rerun()
                except Exception as e: fail(e)
    for t in db.tables(rid):
        with st.container(border=True):
            st.markdown("**"+t["label"]+"**")
            url=base+"?"+urlencode({"table":t["token"]})
            buf=io.BytesIO();qrcode.make(url).save(buf,format="PNG")
            st.image(buf.getvalue(),width=180)
            st.download_button("Download QR PNG",buf.getvalue(),file_name=f'table-{t["id"][:8]}.png',mime="image/png",key="qr_"+t["id"])
            st.link_button("Open customer menu",url)

if st.query_params.get("table"):
    t=db.table(st.query_params["table"])
    if t: customer(t)
    else: st.error("Invalid table QR.");st.stop()
elif st.query_params.get("order"):
    hero("Track your order.","Your food journey, live.");notice();track(st.query_params["order"])
else:
    page=staff_login()
    {"Overview":overview,"Kitchen":kitchen,"Billing":billing,"Menu & stock":inventory,"Tables & QR":tables_ui}[page]()
st.caption("AIOLUTION Smart Dine · Created by Sunita Kumari Panicker · MVP V2")
