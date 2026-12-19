"""Streamlit development UI for dine-in groups."""
import html
import re
import streamlit as st
from dining import ALLERGENS
from store import ident, RuleError, STAGES

def amount(n): return f"₹{n/100:,.2f}"

def receipt(g):
    lines=["SMARTDINE — DEMO GROUP RECEIPT",f"Group {g['id'][:8].upper()}",f"Payment method: {g['payment_method']}",""]
    for o in g["orders"]:
        lines.append(f"{o['label']} · Ticket {o['ticket_number']}")
        for i in o["items"]: lines.append(f"{i['qty']} × {i['name']} — {amount(i['qty']*i['unit_paise'])}")
    return "\n".join(lines+[f"TOTAL: {amount(g['total_paise'])}","DEMO ONLY — NOT A TAX INVOICE"])

def customer_group(db,t,photo_renderer=None):
    tid=t["id"]
    prefix="group_"+tid
    codekey=prefix+"_code"
    st.subheader("🍽️ "+t["label"])
    st.caption("One bill per family, even across tables. Share the family code only with people paying together.")
    if not st.session_state.get(codekey):
        if st.session_state.get(prefix+"_join_request"):
            waiting_to_join(db,tid,prefix,codekey)
            return
        s=db.seats(tid)
        st.metric("Available seats",max(0,s["capacity"]-s["occupied"]))
        if not s["capacity"]: st.warning("Ask staff to configure table seating.")
        with st.form(prefix+"_create"):
            party=st.number_input("Number of family guests at this table",min_value=1,max_value=max(1,s["capacity"]),value=1)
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
            code=st.text_input("Family code (e.g. AB123)",max_chars=32)
            party_at_table=st.number_input("Family guests at this table (including yourself)",min_value=1,max_value=max(1,s["capacity"]),value=1,key=prefix+"_join_party")
            st.caption("Use the same family code from any table in this restaurant. If seats are already reserved, use the existing family guest count or fewer.")
            join=st.form_submit_button("Request to join my family")
        if join:
            try:
                # Compatibility with already-issued 16-character private codes.
                if re.fullmatch(r"[A-Fa-f0-9]{16}",code.strip()):
                    g=db.group(tid,code)
                    if g["status"]!="OPEN": raise RuleError("This group is no longer accepting new members.")
                    st.session_state[codekey]=g["join_code"]
                else:
                    st.session_state[prefix+"_join_request"]=db.request_join(tid,t["restaurant_id"],code,party_at_table)
                st.rerun()
            except RuleError as e: st.error(str(e))
        return
    try: g=db.group(tid,st.session_state[codekey])
    except RuleError as e:
        st.error(str(e))
        if st.button("Return to table"): st.session_state.pop(codekey,None);st.rerun()
        return
    st.markdown(f"### Family / dining group #{g['id'][:8].upper()} · {g['total_guests']} guests")
    st.caption("Family tables: "+", ".join(t["label"] for t in g["tables"]))
    if g["status"]=="OPEN":
        family_code=db.invite_code(tid,g["join_code"])
        st.markdown("**Family code (share with your family)**")
        st.code(family_code,language=None)
        st.caption("Family members scan their own table QR, enter this code and wait for your approval.")
        invitation_panel(db,tid,g["join_code"],prefix)
    if st.button("Leave this group on this phone",key=prefix+"_leave"):
        st.session_state.pop(codekey,None);st.rerun()
    if g["status"]=="OPEN":
        # Interactive quantities are outside a form so the total updates immediately.
        # The timed status fragment below never reruns this menu or its inputs.
        # Bind every widget and submission to a single immutable draft generation.
        # A late second tap on the old button cannot submit a new order.
        draft_root=prefix+"_draft_"+g["id"]+"_"
        request_id=st.session_state.setdefault(draft_root+"generation",ident())
        draft=draft_root+request_id+"_"
        st.subheader("Choose your food")
        cart={}
        instructions={}
        total=0
        for m in db.menu(t["restaurant_id"],available=True,photos=True):
            with st.container(border=True):
                if photo_renderer:
                    with st.container():
                        photo_renderer(m)
                cols=st.columns([3,1])
                cols[0].markdown(f"**{m['name']}** — {amount(m['price_paise'])} each")
                key=draft+"qty_"+m["id"]
                maximum=min(100,m["stock"])
                if st.session_state.get(key,0)>maximum:
                    st.session_state[key]=maximum
                    st.warning("Available quantity has changed.")
                q=cols[1].number_input("Qty",0,maximum,key=key,label_visibility="collapsed")
                if q:
                    cart[m["id"]]=q
                    line=q*m["price_paise"]
                    total+=line
                    cols[0].caption(f"{q} × {amount(m['price_paise'])} = {amount(line)}")
                    note=st.text_input("Cooking preference (optional)",max_chars=160,key=draft+"pref_"+m["id"],placeholder="Mild, dry, gravy, no sugar")
                    instructions[m["id"]]=[note]*q
        st.metric("Current cart total",amount(total))
        st.markdown("**Food allergies / special requirements**")
        allergies=[a for a in ALLERGENS if st.checkbox(a,key=draft+"allergy_"+a)]
        comment=st.text_area("Other allergies or cooking preferences (please identify the dish)",max_chars=500,key=draft+"comment")
        st.warning("Tell staff directly about any food allergy. Selecting an option does not guarantee allergen-free preparation.")
        if st.button("Send order directly to kitchen",type="primary",key=draft+"submit",disabled=not cart):
            try:
                db.submit_group_order(tid,g["join_code"],cart,request_id,allergies,comment,instructions)
                # The persisted order ID is the same ID as the submitted draft.
                # Rotate all widget keys before showing the next empty cart.
                st.session_state[draft_root+"generation"]=ident()
                st.session_state[prefix+"_sent"]=True
                st.rerun()
            except RuleError as e: st.error(str(e))
            except Exception: st.error("Could not confirm submission. Retry with the same order.")
    group_live_panel(db,tid,g["join_code"],prefix,g["status"])


@st.fragment(run_every="3s")
def waiting_to_join(db,tid,prefix,codekey):
    request_id=st.session_state.get(prefix+"_join_request")
    result=db.join_status(tid,request_id)
    if result["status"]=="APPROVED":
        st.session_state[codekey]=result["join_code"]
        st.session_state.pop(prefix+"_join_request",None)
        st.rerun()
    elif result["status"]=="PENDING":
        st.info("Waiting for a family member to approve your request on their phone.")
    else:
        st.warning("Join request expired or was declined. Ask your family for a new request.")
    if st.button("Check approval / refresh",key=prefix+"_join_refresh"): st.rerun()
    if st.button("Cancel request / back to table",key=prefix+"_join_back"):
        db.cancel_join(tid,request_id)
        st.session_state.pop(prefix+"_join_request",None)
        st.rerun()

@st.fragment(run_every="3s")
def invitation_panel(db,tid,secret,prefix):
    for j in db.pending_joins(tid,secret):
        with st.container(border=True):
            st.warning(f"Family join request · {j['label']} · {j['party_size']} guest(s)")
            st.caption("Only approve a request from someone you know who will share your bill.")
            a,b=st.columns(2)
            if a.button("Approve",key=prefix+"_approve_"+j["id"]):
                try: db.resolve_join(tid,secret,j["id"],True);st.rerun()
                except RuleError as e: st.error(str(e))
            if b.button("Decline",key=prefix+"_reject_"+j["id"]):
                try: db.resolve_join(tid,secret,j["id"],False);st.rerun()
                except RuleError as e: st.error(str(e))

@st.fragment(run_every="5s")
def group_live_panel(db,tid,code,prefix,initial_status):
    """Independent refresh: fetch order and billing state without disturbing the cart."""
    st.subheader("Your live orders & group bill")
    try:
        g=db.group(tid,code)
    except RuleError as e:
        st.error(str(e))
        return
    except Exception:
        st.warning("Could not refresh orders. Retrying in 5 seconds.")
        return
    if g["status"]!=initial_status:
        st.rerun()
    if st.session_state.pop(prefix+"_sent",False):
        st.success("Order received and sent to the kitchen.")
    a,b=st.columns(2)
    a.metric("Group bill · submitted orders",amount(g["total_paise"]))
    b.metric("Orders",len(g["orders"]))
    st.caption("Includes all order subtotals below, once each. Excludes the unsent cart.")
    if not g["orders"]:
        st.info("Your submitted orders will appear here.")
    for o in g["orders"]:
        with st.container(border=True):
            st.markdown(f"**{o['label']} · Ticket {o['ticket_number']} · Order #{o['id'][:8].upper()}**")
            status=o["status"]
            labels={"NEW":"New order · received","PREPARING":"Preparing","READY":"Ready to serve","SERVED":"Served"}
            st.markdown(f'<div class="sd-status sd-status-{status.lower()}">{html.escape(labels[status])}</div>',unsafe_allow_html=True)
            st.progress((STAGES.index(status)+1)/len(STAGES),text=labels[status])
            for i in o["items"]:
                st.write(f"{i['qty']} × {i['name']} · {amount(i['qty']*i['unit_paise'])}")
            st.markdown(f"**Order subtotal (included in group bill): {amount(o['total_paise'])}**")
    st.caption("Live kitchen status refreshes every 5 seconds.")
    if st.button("Refresh orders now",key=prefix+"_refresh"):
        st.rerun()
    if g["status"]=="OPEN":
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

def staff_bills(db,r,day,groups=None):
    st.subheader("Dining groups · consolidated bills and seat clearance")
    for g in db.staff_groups(r,day) if groups is None else groups:
        with st.container(border=True):
            st.write(f"**{', '.join(t['label'] for t in g['tables'])} · Group #{g['id'][:8].upper()}**")
            if g.get("short_code"): st.caption("Family code: "+g["short_code"])
            st.write(f"{g['total_guests']} guests · {g['status'].replace('_',' ').title()}")
            if g["status"]=="PAID" and not g["on_selected_date"]:
                st.caption("Paid on another business date — shown only for seat clearance, excluded from selected-date collections.")
            if not g["orders"]:
                st.caption("No food ordered yet.")
            for o in g["orders"]:
                st.markdown(f"**{o['label']} · Ticket {o['ticket_number']} · Order #{o['id'][:8].upper()} · {o['status'].title()}**")
                for i in o["items"]:
                    st.write(f"{i['qty']} × {i['name']} @ {amount(i['unit_paise'])} = {amount(i['qty']*i['unit_paise'])}")
                st.caption(f"Order subtotal: {amount(o['total_paise'])}")
            st.markdown(f"**Consolidated group total: {amount(g['total_paise'])}**")
            st.caption(f"Collected: {amount(g['collected_paise'])} · Outstanding: {amount(g['pending_paise'])} (subtotals included above)")
            if g["status"]=="BILL_REQUESTED" and g["payment_method"]=="CASH":
                st.warning("💵 CASH COLLECTION REQUESTED")
                if st.button("Confirm cash received (demo)",key="cash_"+g["id"]):
                    try: db.confirm_cash(r,g["id"]);st.rerun()
                    except RuleError as e: st.error(str(e))
            elif g["status"]=="BILL_REQUESTED": st.info("Awaiting online test payment")
            if g["status"] in ("PAID","CLOSED"):
                st.download_button("Group demo receipt",receipt(g),file_name="group-"+g["id"][:8]+".txt",key="gr_"+g["id"])
            if g["status"]=="PAID" or (g["status"]=="OPEN" and not g["orders"]):
                if st.button("Clear seats after guests leave" if g["status"]=="PAID" else "Cancel empty group and release seats",key="clear_"+g["id"]):
                    try: db.close_group(r,g["id"]);st.rerun()
                    except RuleError as e: st.error(str(e))

def seat_settings(db,r,t):
    s=db.seats(t["id"])
    st.caption(f"Seats occupied: {s['occupied']} / {s['capacity'] or 'not configured'}")
    with st.form("capacity_"+t["id"]):
        cap=st.number_input("Seat capacity",1,30,max(1,s["capacity"]))
        if st.form_submit_button("Save seat capacity"):
            try: db.set_capacity(r,t["id"],cap);st.rerun()
            except RuleError as e: st.error(str(e))
