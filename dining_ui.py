"""Streamlit development UI for dine-in groups."""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import streamlit as st
from staff_presentation import section_header
from dining import ALLERGENS
from v3_ui import group_menu, staff_payment_form
from v3_store import PAYMENT_METHODS
from store import ident, RuleError

def amount(n): return f"₹{n/100:,.2f}"

def receipt(g):
    parts=g.get("payments",[])
    payment=", ".join(PAYMENT_METHODS[p["method"]]+" "+amount(p["amount_paise"]) for p in parts) if parts else g["payment_method"]
    lines=["SMARTDINE — DEMO GROUP RECEIPT",f"Group {g['id'][:8].upper()}",f"Payment method: {payment}",""]
    for o in g["orders"]:
        lines.append(f"Order {o['order_number']} · #{o['id'][:8].upper()}")
        for i in o["items"]: lines.append(f"{i['qty']} × {i['name']} — {amount(i['qty']*i['unit_paise'])}")
        lines.extend([f"Order total: {amount(o['total_paise'])}",""])
    return "\n".join(lines+[f"TOTAL: {amount(g['total_paise'])}","DEMO ONLY — NOT A TAX INVOICE"])

def customer_group(db,t,render_photo,photo_credits):
    tid=t["id"]
    prefix="group_"+tid
    codekey=prefix+"_code"
    st.subheader("🍽️ "+t["label"])
    stepkey=prefix+"_onboarding"
    if not st.session_state.get(codekey):
        with st.container(key="sd_dining_onboarding"):
            if st.session_state.get(stepkey)=="join":
                st.markdown('<div class="sd-dining-step">Join a family</div>',unsafe_allow_html=True)
                st.subheader("Enter your family number")
                st.caption("Ask your family for their four-character number, such as AB12. Only join people paying together.")
                with st.form(prefix+"_join"):
                    code=st.text_input("Family number",type="password",placeholder="AB12",max_chars=16)
                    join=st.form_submit_button("Join family",type="primary",use_container_width=True)
                if join:
                    try:
                        g=db.join_family(t["token"],code)
                        st.session_state[codekey]=g["join_code"]
                        st.session_state[stepkey]="menu"
                        st.session_state[prefix+"_individual"]=False
                        st.rerun()
                    except RuleError as e: st.error(str(e))
                if st.button("Back to start",key=prefix+"_back",use_container_width=True):
                    st.session_state.pop(stepkey,None)
                    st.rerun()
                return
            s=db.seats(tid)
            available=max(0,s["capacity"]-s["occupied"])
            if st.session_state.get(stepkey)=="party":
                st.subheader("How many people are dining?")
                if available>=2:
                    party=st.selectbox("Number of people",list(range(2,available+1)),index=None,
                                       placeholder="Select number of people",key=prefix+"_party")
                    if party is not None and st.button("Start dining",key=prefix+"_start",type="primary",use_container_width=True):
                        try:
                            req=st.session_state.setdefault(prefix+"_create_id",ident())
                            g=db.create_group(tid,t["restaurant_id"],party,req)
                            st.session_state[codekey]=g["join_code"]
                            st.session_state[stepkey]="family"
                            st.session_state[prefix+"_individual"]=False
                            st.session_state.pop(prefix+"_create_id",None)
                            st.rerun()
                        except RuleError as e: st.error(str(e))
                else:
                    st.info("Not enough free seats for a new family group. Ask staff for assistance.")
                if st.button("Back to start",key=prefix+"_back",use_container_width=True):
                    st.session_state.pop(stepkey,None)
                    st.session_state.pop(prefix+"_create_id",None)
                    st.rerun()
                return
            st.subheader("Welcome! How would you like to order?")
            photo=Path(__file__).resolve().parent/"assets"/"restaurant-login.jpg"
            if photo.is_file():
                st.image(str(photo),use_container_width=True)
            if not s["capacity"]:
                st.warning("Ask staff to configure table seating.")
            elif not available:
                st.info("This table is full. Join your existing family below or ask staff for assistance.")
            if st.button("Individual order",key=prefix+"_individual_start",type="primary",use_container_width=True,disabled=available<1):
                try:
                    req=st.session_state.setdefault(prefix+"_create_id",ident())
                    g=db.create_group(tid,t["restaurant_id"],1,req)
                    st.session_state[codekey]=g["join_code"]
                    st.session_state[stepkey]="menu"
                    st.session_state[prefix+"_individual"]=True
                    st.session_state.pop(prefix+"_create_id",None)
                    st.rerun()
                except RuleError as e: st.error(str(e))
            if st.button("Family / Group order",key=prefix+"_family_path",use_container_width=True,disabled=available<2):
                st.session_state[stepkey]="party"
                st.session_state.pop(prefix+"_create_id",None)
                st.rerun()
            if st.button("Join an existing family",key=prefix+"_join_path",use_container_width=True):
                st.session_state[stepkey]="join"
                st.rerun()
        return
    try: g=db.group(tid,st.session_state[codekey])
    except RuleError as e:
        st.error(str(e))
        if st.button("Return to table",key=prefix+"_return"):
            st.session_state.pop(codekey,None)
            st.session_state.pop(stepkey,None)
            st.session_state.pop(prefix+"_individual",None)
            st.rerun()
        return
    if st.session_state.get(stepkey)=="family":
        with st.container(key="sd_dining_onboarding"):
            st.markdown('<div class="sd-dining-step">Step 2 of 3</div>',unsafe_allow_html=True)
            st.subheader("Your family number")
            try:
                st.code(db.family_number(tid,g["join_code"]),language=None)
            except RuleError as e:
                st.warning(str(e))
            st.caption(f'{g["party_size"]} guests · One consolidated bill')
            st.info("Share this private family number only with members of your group. They should scan this table's QR and select Join an existing family.")
            if st.button("Continue to menu",key=prefix+"_continue",type="primary",use_container_width=True):
                st.session_state[stepkey]="menu"
                st.rerun()
        return
    individual=st.session_state.get(prefix+"_individual",False)
    st.markdown('<div class="sd-dining-step">Dining</div>',unsafe_allow_html=True)
    if individual:
        st.caption("Individual order · Separate bill")
    else:
        st.caption(f"Dining group #{g['id'][:8].upper()} · {g['party_size']} guests")
        if g["status"]=="OPEN":
            with st.expander("Show family number"):
                try:
                    st.code(db.family_number(tid,g["join_code"]),language=None)
                except RuleError as e:
                    st.warning(str(e))
    if st.button("Refresh orders",key=prefix+"_refresh"): st.rerun()
    if st.button("Leave this dining session" if individual else "Leave this group on this phone",key=prefix+"_leave"):
        st.session_state.pop(codekey,None)
        st.session_state.pop(stepkey,None)
        st.session_state.pop(prefix+"_individual",None)
        st.rerun()
    if g["status"]=="OPEN":
        draftkey=prefix+"_draft_"+g["id"]
        noticekey=draftkey+"_sent"
        if st.session_state.pop(noticekey,False):
            st.success("Order sent to kitchen. You can place another separate order.")
        if draftkey not in st.session_state:
            st.session_state[draftkey]=ident()
        if st.session_state[draftkey] is None:
            if st.button("Order again",key=prefix+"_again_"+g["id"],type="primary",use_container_width=True):
                st.session_state[draftkey]=ident()
                st.rerun()
        else:
            request_id=st.session_state[draftkey]
            draft_prefix=prefix+"_draft_"+g["id"]+"_"+request_id
            restaurant=t["restaurant_id"]
            items=db.menu(restaurant,available=True)
            cart=group_menu(items,draft_prefix,render_photo,lambda ids:db.menu_photos(restaurant,ids))
            menu_names={m["id"]:m["name"] for m in items}
            with st.form(draft_prefix):
                notes={}
                if cart:
                    st.markdown("**Cooking instructions per dish (optional)**")
                    for mid,qty in cart.items():
                        note=st.text_input(f"{menu_names.get(mid,'Dish')} × {qty}",max_chars=160,key=draft_prefix+"_note_"+mid,placeholder="e.g. Mild, no onion")
                        if note.strip(): notes[mid]=[note.strip()]*qty
                st.markdown("**Food allergies / special requirements**")
                allergies=[a for a in ALLERGENS if st.checkbox(a,key=draft_prefix+"_allergy_"+a)]
                comment=st.text_area("Other allergies or cooking preferences (please identify the dish)",max_chars=500,key=draft_prefix+"_comment")
                st.warning("Tell staff directly about any food allergy. Selecting an option does not guarantee allergen-free preparation.")
                submit=st.form_submit_button("Send order directly to kitchen",type="primary")
            photo_credits()
            if submit:
                try:
                    db.submit_group_order(tid,g["join_code"],cart,request_id,allergies,comment,notes)
                    st.session_state[draftkey]=None
                    st.session_state.pop(draft_prefix+"_cart",None)
                    st.session_state[noticekey]=True
                    st.rerun()
                except RuleError as e: st.error(str(e))
    live_group_panel(db,tid,g["join_code"],prefix,individual,g["status"])

def _set_cancel_confirmation(key, show):
    if show:
        st.session_state[key]=True
    else:
        st.session_state.pop(key,None)

def _cancel_ticket(db,tid,code,oid,number,confirmkey,feedbackkey):
    """Run before the fragment renders, so the next snapshot already reflects cancellation."""
    st.session_state.pop(confirmkey,None)
    try:
        changed=db.cancel_group_order(tid,code,oid)
        message=(f"Order {number} cancelled. Removed from your group bill and stock restored."
                 if changed else f"Order {number} was already cancelled. It is not charged.")
        st.session_state[feedbackkey]=("success",message)
    except RuleError as exc:
        st.session_state[feedbackkey]=("warning",str(exc))
    except Exception:
        st.session_state[feedbackkey]=("error","Cancellation could not be confirmed. Check the refreshed order status or ask staff before retrying.")

@st.fragment(run_every="5s")
def live_group_panel(db,tid,code,prefix,individual,initial_status):
    try:
        g=db.group(tid,code)
    except RuleError as e:
        st.warning(str(e))
        return
    except Exception:
        st.error("Live order status is temporarily unavailable. Retrying automatically; do not place the same order again.")
        return
    if g["status"]!=initial_status:
        # A bill has been requested, reopened, paid or closed from another
        # device. Rebuild the form once to reflect the authoritative state.
        st.rerun()
    st.subheader("Live order status")
    st.caption("Kitchen status updates automatically every 5 seconds while this page is open.")
    st.caption("Last checked: "+datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%I:%M:%S %p IST"))
    feedbackkey=prefix+"_cancel_feedback_"+g["id"]
    feedback=st.session_state.get(feedbackkey)
    if feedback:
        getattr(st,feedback[0])(feedback[1])
    if not g["orders"]:
        st.info("No active submitted orders. Any cancelled orders are listed below and are not charged.")
    if g["orders"]: st.subheader("Submitted orders")
    for o in g["orders"]:
        with st.container(border=True):
            st.write(f"**Order {o['order_number']}** · #{o['id'][:8].upper()} · {o['status'].title()}")
            for i in o["items"]: st.write(f"{i['qty']} × {i['name']} · {amount(i['qty']*i['unit_paise'])}")
            st.markdown(f"**Order {o['order_number']} total: {amount(o['total_paise'])}**")
            # Use the same kitchen stage colors and keep the cancellation
            # controls scoped to the exact immutable ticket ID.
            status=o["status"]
            stage={"NEW":(1,"New order received"),"PREPARING":(2,"Preparing"),"READY":(3,"Ready to serve"),"SERVED":(4,"Served")}.get(status)
            if stage:
                st.markdown(f'<div class="sd-status sd-status-{status.lower()}">{stage[1]}</div>',unsafe_allow_html=True)
                st.progress(stage[0]/4,text="Current status: "+stage[1])
            confirmkey=prefix+"_cancel_confirm_"+o["id"]
            eligible=g["status"]=="OPEN" and status=="NEW" and o["payment_status"]=="PENDING" and not o.get("acknowledged_at")
            if eligible:
                if st.session_state.get(confirmkey):
                    st.warning(f"Cancel Order {o['order_number']}? {amount(o['total_paise'])} will be removed from your bill.")
                    yes,no=st.columns(2)
                    yes.button("Confirm cancellation",key=prefix+"_cancel_yes_"+o["id"],
                               on_click=_cancel_ticket,args=(db,tid,code,o["id"],o["order_number"],confirmkey,feedbackkey))
                    no.button("Keep order",key=prefix+"_cancel_no_"+o["id"],
                              on_click=_set_cancel_confirmation,args=(confirmkey,False))
                else:
                    st.button("Cancel order",key=prefix+"_cancel_"+o["id"],
                              on_click=_set_cancel_confirmation,args=(confirmkey,True))
            else:
                if st.session_state.pop(confirmkey,None):
                    st.warning("The kitchen has already acknowledged or started this order. Cancellation was not applied.")
                if g["status"]=="OPEN":
                    st.caption("Kitchen has accepted this order. Ask staff if you need to cancel it.")
    if g.get("cancelled_orders"):
        with st.expander("Cancelled orders (not charged)"):
            for o in g["cancelled_orders"]:
                st.caption(f"Order {o['order_number']} · #{o['id'][:8].upper()} · Cancelled · {amount(o['total_paise'])} removed from bill")
                for i in o["items"]: st.write(f"{i['qty']} × {i['name']}")
    if g["status"]=="OPEN":
        a,b=st.columns(2)
        a.metric("Your bill" if individual else "Current group subtotal",amount(g["total_paise"]))
        b.metric("Orders",len(g["orders"]))
        st.caption("The number of guests does not determine the number of orders. All submitted, non-cancelled orders are counted once.")
        if g["orders"]:
            with st.expander("Review group bill" if not individual else "Review your bill"):
                for o in g["orders"]:
                    st.write(f"Order {o['order_number']} · {amount(o['total_paise'])}")
                st.markdown(f"**Current total: {amount(g['total_paise'])}**")
                st.caption("You can order again before requesting or paying the final bill.")
        st.subheader("Pay after dining")
        method=st.radio("Payment method",["Cash","Pay at counter (UPI/card/split)","Online (test only)"],horizontal=True,key=prefix+"_method")
        if st.button("Request final bill" if individual else "Request final group bill",disabled=not g["orders"] or any(o["status"]!="SERVED" for o in g["orders"]),key=prefix+"_bill"):
            try: db.request_bill(tid,g["join_code"],"ONLINE_TEST" if method=="Online (test only)" else "CASH");st.rerun()
            except RuleError as e: st.error(str(e))
        st.caption("The bill becomes available once all orders are served.")
    elif g["status"]=="BILL_REQUESTED":
        st.metric("Final bill" if individual else "Final group bill",amount(g["total_paise"]))
        if g["payment_method"]=="CASH": st.info("Counter collection requested. Pay staff by your chosen method; staff will record the payment.")
        else:
            st.warning("Online payment simulation — no money is collected.")
            if st.button("Simulate successful payment",key=prefix+"_simulate_"+g["bill_request_id"]):
                try: db.simulate_group_payment(tid,g["join_code"],g["bill_request_id"]);st.rerun()
                except RuleError as e: st.error(str(e))
        if st.button("Order again — reopen unpaid bill",key=prefix+"_reopen_"+g["bill_request_id"]):
            try:
                db.reopen_bill(tid,g["join_code"],g["bill_request_id"])
                st.session_state[prefix+"_draft_"+g["id"]]=ident()
                st.rerun()
            except RuleError as e: st.error(str(e))
        st.caption("Reopen only if payment has not been handed over or completed. A paid bill cannot be reopened.")
    elif g["status"]=="CLOSED" and not g["orders"]:
        st.info("This empty group was closed by staff.")
    else:
        st.metric("Final bill" if individual else "Final group bill",amount(g["total_paise"]))
        st.success("Group bill marked paid.")
        st.download_button("Download group demo receipt",receipt(g),file_name="group-receipt.txt",key=prefix+"_receipt")

def staff_cancel_form(db,r,o,place):
    """Shared by the kitchen and billing screens; the store checks permission."""
    key=place+"_staff_cancel_"+o["id"]
    with st.expander("Cancel this order"):
        with st.form(key):
            reason=st.text_input("Reason",max_chars=200,key=key+"_reason")
            restock=st.checkbox("Return portions to stock (food not used)",value=o["status"]=="NEW",key=key+"_stock_"+o["status"])
            if st.form_submit_button("Confirm cancellation"):
                try: db.cancel_order_by_staff(r,o["id"],reason,restock);st.rerun()
                except RuleError as e: st.error(str(e))
                except Exception: st.error("Cancellation could not be confirmed. Refresh and check the order.")

def staff_bills(db,r,day):
    st.markdown(section_header("Dining groups · bills and seat clearance"),unsafe_allow_html=True)
    for g in db.staff_groups(r,day):
        with st.container(border=True):
            st.write(f"**{g['label']} · Group #{g['id'][:8].upper()}**")
            st.write(f"{g['party_size']} guests · {g['status'].replace('_',' ').title()}")
            for o in g["orders"]:
                st.write(f"Order {o['order_number']} · {o['status'].title()} · {amount(o['total_paise'])}")
                for i in o["items"]:
                    st.caption(f"{i['qty']} × {i['name']} · {amount(i['qty']*i['unit_paise'])}")
                if g["status"] in ("OPEN","BILL_REQUESTED") and o["payment_status"]=="PENDING":
                    staff_cancel_form(db,r,o,"bill")
            if g.get("cancelled_orders"):
                with st.expander("Cancelled orders · not charged"):
                    for o in g["cancelled_orders"]:
                        st.caption(f"Order {o['order_number']} · {amount(o['total_paise'])} removed")
                        for i in o["items"]: st.caption(f"{i['qty']} × {i['name']}")
            st.markdown(f"**{'Current subtotal' if g['status']=='OPEN' else 'Final group total'}: {amount(g['total_paise'])}**")
            if g["status"]=="BILL_REQUESTED":
                st.info("Payment requested · verify the amount before recording a demo collection.")
                staff_payment_form(db,r,g)
            if g["status"] in ("PAID","CLOSED"):
                parts=db.collection_breakdown(r,g["id"])
                for part in parts: st.caption(PAYMENT_METHODS[part["method"]]+" · "+amount(part["amount_paise"])+" ("+part["source"].replace("_"," ").lower()+")")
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
