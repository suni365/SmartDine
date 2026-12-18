"""Streamlit development UI for dine-in groups."""
import streamlit as st
import html
from presentation import receipt_pdf
from dining import ALLERGENS
from store import ident, RuleError

def amount(n): return f"₹{n/100:,.2f}"

def receipt(g):
    lines=["SMARTDINE — DEMO GROUP RECEIPT",f"Group {g['display_ref']}",f"Payment method: {g['payment_method']}",""]
    for o in g["orders"]:
        for i in o["items"]: lines.append(f"{i['qty']} × {i['name']} — {amount(i['qty']*i['unit_paise'])}")
    return "\n".join(lines+[f"TOTAL: {amount(g['total_paise'])}","DEMO ONLY — NOT A TAX INVOICE"])

def customer_group(db,t,photo=None,photo_credits=None):
    tid=t["id"]
    prefix="group_"+tid
    codekey=prefix+"_code"
    st.markdown(f'<div class="table-badge">🍽️ {html.escape(t["label"])}</div>',unsafe_allow_html=True)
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
    prefix += "_"+g["id"]
    st.caption(f"Dining group #{g['display_ref']} · {g['party_size']} guests")
    with st.expander("Show private join code"):
        st.code(g["join_code"],language=None)
        st.caption("Use the copy control to share privately with your family.")
    if st.button("Leave this group on this phone",key=prefix+"_leave"):
        st.session_state.pop(codekey,None);st.rerun()
    if st.session_state.pop(prefix+"_submitted",False):
        st.success("Order received by kitchen. Follow its progress below.")
    group_live(db,t,g["join_code"],prefix,g["status"])
    if g["status"]!="OPEN": return

    # A separate cart ID per submission prevents stale clicks from creating another order.
    req=st.session_state.setdefault(prefix+"_order_id",ident())
    key=prefix+"_"+req
    error=st.session_state.pop(key+"_error",None)
    if error: st.error(error)
    st.subheader("Choose your food")
    cart={}; instructions={}; selected=[]
    for m in db.menu(t["restaurant_id"],available=True,photos=True):
        with st.container(border=True):
            if photo: photo(m)
            st.markdown("**"+m["name"]+"**")
            st.caption(m["description"])
            st.markdown("**"+amount(m["price_paise"])+"**")
            q=st.number_input("Quantity · "+m["name"],0,min(100,m["stock"]),0,key=key+"qty_"+m["id"])
            if q:
                cart[m["id"]]=q; selected.append((m,q))
                split=q>1 and st.checkbox("Different cooking preferences per portion",key=key+"split_"+m["id"])
                if split:
                    instructions[m["id"]]=[st.text_input(f"Portion {n+1} preferences",max_chars=160,key=key+"note_"+m["id"]+str(n)) for n in range(q)]
                else:
                    note=st.text_input("Cooking preferences (optional)",max_chars=160,key=key+"note_"+m["id"])
                    instructions[m["id"]]=[note]*q
    st.markdown("**Food allergies / special requirements**")
    allergies=[a for a in ALLERGENS if st.checkbox(a,key=key+a)]
    comment=st.text_area("Other allergies or cooking preferences (please identify the dish)",max_chars=500,key=key+"comment")
    st.warning("Tell staff directly about any food allergy. Selecting an option does not guarantee allergen-free preparation.")
    if photo_credits: photo_credits()
    st.subheader("Your order summary")
    total=sum(m["price_paise"]*q for m,q in selected)
    for m,q in selected: st.write(f"{q} × {m['name']} — {amount(m['price_paise']*q)}")
    colour_metric("Current cart total",amount(total),"teal")
    method=st.radio("When would you like to pay?",["Pay online now (test only)","Pay after dining"],key=key+"method")
    prepaid=method.startswith("Pay online now")
    if prepaid:
        st.info("Simulation only. A successful test payment sends this order to the kitchen; failure or cancellation leaves your cart unchanged.")
        if st.button("Simulate payment failure",key=key+"fail",disabled=not cart): st.warning("Test payment failed. Nothing sent to kitchen.")
        if st.button("Cancel test payment",key=key+"cancel",disabled=not cart): st.info("Payment cancelled. Your cart is saved.")
    def queue():
        st.session_state[key+"_queued"]=(dict(cart),list(allergies),comment,dict(instructions),prepaid,total)
    st.button("Simulate payment success & send to kitchen" if prepaid else "Send order directly to kitchen",key=key+"submit",type="primary",disabled=not cart,on_click=queue,use_container_width=True)
    if key+"_queued" in st.session_state:
        snapshot=st.session_state.pop(key+"_queued")
        try:
            db.submit_group_order(tid,g["join_code"],snapshot[0],req,snapshot[1],snapshot[2],snapshot[3],prepaid=snapshot[4],expected_total=snapshot[5])
        except RuleError as e: st.error(str(e))
        except Exception: st.error("Could not confirm order. Retry the same unchanged cart to avoid duplicates.")
        else:
            st.session_state.pop(prefix+"_order_id",None)
            st.session_state[prefix+"_submitted"]=True
            st.rerun()

def colour_metric(label,value,tone):
    st.markdown(f'<div class="sd-kpi sd-{tone}"><div class="sd-kpi-label">{html.escape(label)}</div><div class="sd-kpi-value">{html.escape(str(value))}</div></div>',unsafe_allow_html=True)

def itemized_bill(g):
    rows=[]
    for o in g["orders"]:
        for i in o["items"]:
            rows.append((o["display_ref"],i["name"],i["qty"],amount(i["unit_paise"]),amount(i["qty"]*i["unit_paise"])))
    if rows:
        headers=["Order","Dish","Qty","Unit","Amount"]
        st.markdown('<div class="sd-report-scroll"><table class="sd-report"><thead><tr>'+"".join("<th>"+h+"</th>" for h in headers)+'</tr></thead><tbody>'+"".join("<tr>"+"".join("<td>"+html.escape(str(x))+"</td>" for x in row)+"</tr>" for row in rows)+"</tbody></table></div>",unsafe_allow_html=True)
    st.write("**Ordered total:** "+amount(g["total_paise"]))
    st.write("**Already paid:** "+amount(g["paid_paise"]))
    st.write("**Balance due:** "+amount(g["balance_paise"]))

def group_pdf(g,restaurant):
    # Reuse the existing printable receipt generator; each round retains its price snapshot.
    order={"id":g["id"],"display_ref":g["display_ref"],"label":g.get("label","Dining group"),"order_type":"DINE_IN","items":[i for o in g["orders"] for i in o["items"]],"total_paise":g["total_paise"],"payment_ref":g["payment_ref"] or "Group settlement", "paid_paise":g["paid_paise"],"balance_paise":g["balance_paise"],"business_date":(g.get("paid_at") or "")[:10]}
    return receipt_pdf(order,restaurant)

@st.fragment(run_every="5s")
def group_live(db,t,code,prefix,rendered_status=None):
    try: g=db.group(t["id"],code)
    except RuleError as e: st.error(str(e)); return
    if rendered_status is not None and rendered_status!=g["status"]: st.rerun()
    colour_metric("Group total",amount(g["total_paise"]),"blue")
    colour_metric("Already paid",amount(g["paid_paise"]),"green")
    colour_metric("Outstanding balance",amount(g["balance_paise"]),"amber")
    st.subheader("Your orders · live status")
    if not g["orders"]: st.caption("Your submitted orders will appear here.")
    for o in g["orders"]:
        with st.container(border=True):
            status=o["status"].lower()
            st.markdown(f'<div class="sd-status sd-status-{status if status in ("new","preparing","ready","served") else "served"}">Order #{html.escape(o["display_ref"])} · {html.escape(o["status"].title())}</div>',unsafe_allow_html=True)
            if status=="ready": st.success("Your food is ready to be served!")
            for i in o["items"]: st.write(f"{i['qty']} × {i['name']} · {amount(i['qty']*i['unit_paise'])}")
            st.caption("Paid (test)" if o["payment_status"]=="PAID" else "Pay after dining")
    if g["status"]=="OPEN":
        if g["orders"]:
            st.subheader("Finish dining")
            method=st.radio("Settle outstanding balance",["Cash","Online (test only)"],horizontal=True,key=prefix+"_method")
            if st.button("Request final group bill" if g["balance_paise"] else "Finish dining — already paid",disabled=any(o["status"]!="SERVED" for o in g["orders"]),key=prefix+"_bill"):
                try: db.request_bill(t["id"],code,"CASH" if method=="Cash" and g["balance_paise"] else "ONLINE_TEST");st.rerun()
                except RuleError as e: st.error(str(e))
            st.caption("Finish after all orders are served. Staff clear seats once the guests leave.")
    elif g["status"]=="BILL_REQUESTED":
        if g["payment_method"]=="CASH": st.info("Cash requested. Staff must confirm receipt.")
        else:
            st.warning("Online payment simulation — no money is collected.")
            if st.button("Simulate successful balance payment",key=prefix+"_simulate"):
                try: db.simulate_group_payment(t["id"],code);st.rerun()
                except RuleError as e: st.error(str(e))
            if st.button("Simulate failed balance payment",key=prefix+"_failed"): st.warning("Payment failed. Balance remains due.")
    elif g["orders"]:
        st.success("Group bill paid.")
        itemized_bill(g)
        restaurant=db.branding(t["restaurant_id"])["name"]
        st.download_button("Download group PDF test receipt",group_pdf(g,restaurant),file_name="group-receipt.pdf",mime="application/pdf",key=prefix+"_pdf")
    else: st.info("This empty group was closed by staff.")

def staff_bills(db,r,day):
    st.subheader("Dining groups · bills and seat clearance")
    for g in db.staff_groups(r,day):
        with st.container(border=True):
            st.write(f"**{g['label']} · Group #{g['display_ref']}**")
            st.write(f"{g['party_size']} guests · {g['status'].replace('_',' ').title()} · {amount(g['total_paise'])}")
            itemized_bill(g)
            if g["status"]=="BILL_REQUESTED" and g["payment_method"]=="CASH":
                st.warning("💵 CASH COLLECTION REQUESTED")
                if st.button("Confirm cash received (demo)",key="cash_"+g["id"]):
                    try: db.confirm_cash(r,g["id"]);st.rerun(scope="fragment")
                    except RuleError as e: st.error(str(e))
            elif g["status"]=="BILL_REQUESTED": st.info("Awaiting online test payment")
            if g["status"] in ("PAID","CLOSED"):
                st.download_button("Group PDF test receipt",group_pdf(g,db.branding(r)["name"]),file_name="group-"+g["display_ref"]+".pdf",mime="application/pdf",key="gr_"+g["id"])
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

