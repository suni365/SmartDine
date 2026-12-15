"""Streamlit development UI for dine-in groups."""
import streamlit as st
from dining import ALLERGENS
from store import ident, RuleError

def amount(n): return f"₹{n/100:,.2f}"

def receipt(g):
    lines=["SMARTDINE — DEMO GROUP RECEIPT",f"Group {g['id'][:8].upper()}",f"Payment method: {g['payment_method']}",""]
    for o in g["orders"]:
        for i in o["items"]: lines.append(f"{i['qty']} × {i['name']} — {amount(i['qty']*i['unit_paise'])}")
    return "\n".join(lines+[f"TOTAL: {amount(g['total_paise'])}","DEMO ONLY — NOT A TAX INVOICE"])

def customer_group(db,t):
    tid=t["id"]
    prefix="group_"+tid
    codekey=prefix+"_code"
    st.subheader("🍽️ "+t["label"])
    st.caption("One bill per dining group. Share your private code only with people paying together.")
    if st.button("Refresh orders",key=prefix+"_refresh"): st.rerun()
    if not st.session_state.get(codekey):
        s=db.seats(tid)
        st.metric("Available seats",max(0,s["capacity"]-s["occupied"]))
        if not s["capacity"]: st.warning("Ask staff to configure table seating.")
        with st.form(prefix+"_create"):
            party=st.number_input("Number of guests in your group",min_value=1,max_value=max(1,s["capacity"]),value=1)
            create=st.form_submit_button("Start a new dining group",disabled=s["capacity"]<=s["occupied"])
        if create:
            try:
                req=st.session_state.setdefault(prefix+"_create_id",ident())
                g=db.create_group(tid,t["restaurant_id"],party,req)
                st.session_state[codekey]=g["join_code"]
                st.session_state.pop(prefix+"_create_id",None)
                st.rerun()
            except RuleError as e: st.error(str(e))
        with st.form(prefix+"_join"):
            code=st.text_input("Private group code",type="password")
            join=st.form_submit_button("Join my family's group")
        if join:
            try:
                g=db.group(tid,code)
                if g["status"]=="CLOSED": raise RuleError("This group has already checked out.")
                st.session_state[codekey]=g["join_code"];st.rerun()
            except RuleError as e: st.error(str(e))
        return
    try: g=db.group(tid,st.session_state[codekey])
    except RuleError as e:
        st.error(str(e))
        if st.button("Return to table"): st.session_state.pop(codekey,None);st.rerun()
        return
    st.caption(f"Dining group #{g['id'][:8].upper()} · {g['party_size']} guests")
    with st.expander("Show private join code"):
        st.code(g["join_code"],language=None)
    if st.button("Leave this group on this phone",key=prefix+"_leave"):
        st.session_state.pop(codekey,None);st.rerun()
    a,b=st.columns(2)
    a.metric("Group bill",amount(g["total_paise"]))
    b.metric("Orders",len(g["orders"]))
    for o in g["orders"]:
        with st.container(border=True):
            st.write(f"Order #{o['id'][:8].upper()} · {o['status'].title()}")
            for i in o["items"]: st.write(f"{i['qty']} × {i['name']} · {amount(i['qty']*i['unit_paise'])}")
    if g["status"]=="OPEN":
        with st.form(prefix+"_order_"+g["id"]):
            st.subheader("Choose your food")
            cart={};instructions={}
            for m in db.menu(t["restaurant_id"],available=True):
                cols=st.columns([3,1])
                cols[0].write(f"**{m['name']}** — {amount(m['price_paise'])}")
                q=cols[1].number_input("Qty",0,min(100,m["stock"]),0,key=prefix+g["id"]+m["id"],label_visibility="collapsed")
                if q: cart[m["id"]]=q
            st.markdown("**Food allergies / special requirements**")
            allergies=[a for a in ALLERGENS if st.checkbox(a,key=prefix+g["id"]+a)]
            comment=st.text_area("Other allergies or cooking preferences (please identify the dish)",max_chars=500)
            st.warning("Tell staff directly about any food allergy. Selecting an option does not guarantee allergen-free preparation.")
            submit=st.form_submit_button("Send order directly to kitchen",type="primary")
        if submit:
            try:
                db.submit_group_order(tid,g["join_code"],cart,st.session_state.setdefault(prefix+"_order_id",ident()),allergies,comment)
                st.session_state.pop(prefix+"_order_id",None)
                for key in list(st.session_state):
                    if key.startswith(prefix+g["id"]): del st.session_state[key]
                st.rerun()
            except RuleError as e: st.error(str(e))
        st.subheader("Pay after dining")
        method=st.radio("Payment method",["Cash","Online (test only)"],horizontal=True,key=prefix+"_method")
        if st.button("Request final group bill",disabled=not g["orders"] or any(o["status"]!="SERVED" for o in g["orders"]),key=prefix+"_bill"):
            try: db.request_bill(tid,g["join_code"],"CASH" if method=="Cash" else "ONLINE_TEST");st.rerun()
            except RuleError as e: st.error(str(e))
        st.caption("The bill becomes available once all orders are served.")
    elif g["status"]=="BILL_REQUESTED":
        if g["payment_method"]=="CASH": st.info("Cash collection requested. Hand cash to staff; staff will confirm payment.")
        else:
            st.warning("Online payment simulation — no money is collected.")
            if st.button("Simulate successful payment",key=prefix+"_simulate"):
                try: db.simulate_group_payment(tid,g["join_code"]);st.rerun()
                except RuleError as e: st.error(str(e))
    elif g["status"]=="CLOSED" and not g["orders"]:
        st.info("This empty group was closed by staff.")
    else:
        st.success("Group bill marked paid.")
        st.download_button("Download group demo receipt",receipt(g),file_name="group-receipt.txt",key=prefix+"_receipt")

def staff_bills(db,r,day):
    st.subheader("Dining groups · bills and seat clearance")
    for g in db.staff_groups(r,day):
        with st.container(border=True):
            st.write(f"**{g['label']} · Group #{g['id'][:8].upper()}**")
            st.write(f"{g['party_size']} guests · {g['status'].replace('_',' ').title()} · {amount(g['total_paise'])}")
            if g["status"]=="BILL_REQUESTED" and g["payment_method"]=="CASH":
                st.warning("💵 CASH COLLECTION REQUESTED")
                if st.button("Confirm cash received (demo)",key="cash_"+g["id"]):
                    try: db.confirm_cash(r,g["id"]);st.rerun(scope="fragment")
                    except RuleError as e: st.error(str(e))
            elif g["status"]=="BILL_REQUESTED": st.info("Awaiting online test payment")
            if g["status"] in ("PAID","CLOSED"):
                st.download_button("Group demo receipt",receipt(g),file_name="group-"+g["id"][:8]+".txt",key="gr_"+g["id"])
            if g["status"]=="PAID" or (g["status"]=="OPEN" and not g["orders"]):
                if st.button("Clear seats after guests leave" if g["status"]=="PAID" else "Cancel empty group and release seats",key="clear_"+g["id"]):
                    try: db.close_group(r,g["id"]);st.rerun(scope="fragment")
                    except RuleError as e: st.error(str(e))

def seat_settings(db,r,t):
    s=db.seats(t["id"])
    st.caption(f"Seats occupied: {s['occupied']} / {s['capacity'] or 'not configured'}")
    with st.form("capacity_"+t["id"]):
        cap=st.number_input("Seat capacity",1,30,max(1,s["capacity"]))
        if st.form_submit_button("Save seat capacity"):
            try: db.set_capacity(r,t["id"],cap);st.rerun()
            except RuleError as e: st.error(str(e))
