"""SmartDine V3 Streamlit workspaces and mobile catalog controls."""
import json
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
from store import RuleError
from v3_store import PERMISSIONS, PAYMENT_METHODS, MANUAL_METHODS, DIETS

def money(n): return f"₹{n/100:,.2f}"

def role_users_ui(db,r):
    st.subheader("Staff accounts")
    st.caption("Create a separate account for each employee. Disabling an account or changing its password revokes active sessions.")
    users=db.staff_users(r)
    if users:
        st.dataframe(pd.DataFrame([{"Username":u["username"],"Employee":u["display_name"],"Role":u["role_name"],"Status":"Active" if u["active"] else "Inactive"} for u in users]),hide_index=True,use_container_width=True)
    roles=db.staff_roles(r)
    options={u["id"]:u for u in users}
    chosen=st.selectbox("Manage employee",["new",*options],format_func=lambda k:"Add new user" if k=="new" else options[k]["display_name"]+" · "+options[k]["username"])
    user=options.get(chosen,{})
    names=[role["name"] for role in roles]
    with st.form("staff_user_"+chosen):
        username=st.text_input("Username",user.get("username",""),max_chars=64)
        display=st.text_input("Employee name",user.get("display_name",""),max_chars=100)
        role=st.selectbox("Assigned role",names,index=names.index(user["role_name"]) if user else names.index("Cashier"))
        active=st.checkbox("Account active",value=bool(user.get("active",1)))
        password=st.text_input("New password" if user else "Initial password",type="password",help="Minimum 12 characters. Leave blank when editing to keep existing password.")
        submit=st.form_submit_button("Save user",type="primary")
    if submit:
        try: db.save_user(r,username,display,role,active,password or None,None if chosen=="new" else chosen)
        except RuleError as e: st.error(str(e))
        else:
            st.session_state["v3_user_saved"]=True;st.rerun()
    if st.session_state.pop("v3_user_saved",False): st.success("Employee account saved.")
    st.divider()
    st.subheader("Roles and permissions")
    st.caption("Choose the workspaces accessible to each role. Owner retains account management and cannot be modified.")
    by_name={x["name"]:x for x in roles}
    selected=st.selectbox("Role to configure",["New role",*by_name])
    if selected=="Owner":
        st.info("Owner has access to every workspace and user management.")
        return
    assigned=json.loads(by_name[selected]["permissions"]) if selected in by_name else []
    with st.form("role_"+selected):
        name=st.text_input("Role name",value="" if selected=="New role" else selected,disabled=selected!="New role")
        perms=[k for k,label in PERMISSIONS.items() if st.checkbox(label,value=k in assigned,key="perm_"+selected+"_"+k)]
        save=st.form_submit_button("Save role",type="primary")
    if save:
        try: db.save_role(r,name,perms)
        except RuleError as e: st.error(str(e))
        else: st.rerun()

def audit_ui(db,r):
    st.subheader("Employee activity audit")
    st.caption("Committed staff changes, sign-ins and sign-outs. Passwords and private tokens are never recorded.")
    records=db.audit_entries(r,1000)
    if not records:
        st.info("No activity recorded.");return
    actors=["All users",*sorted({x["actor_name"] for x in records})]
    actor=st.selectbox("Filter by user",actors)
    actions=["All actions",*sorted({x["action"] for x in records})]
    action=st.selectbox("Filter by action",actions)
    selected=[x for x in records if (actor=="All users" or x["actor_name"]==actor) and (action=="All actions" or x["action"]==action)]
    display=[{"Time (IST)":datetime.fromisoformat(x["occurred_at"]).astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y %H:%M:%S"),"User":x["actor_name"],"Role":x["role_name"],"Action":x["action"].replace("_"," ").title(),"Reference":x["entity_id"],"Previous":x["old_value"],"New":x["new_value"]} for x in selected]
    st.dataframe(pd.DataFrame(display),hide_index=True,use_container_width=True)
    st.download_button("Download audit CSV",pd.DataFrame(display).to_csv(index=False),"smartdine-audit.csv","text/csv")
    for x in display[:25]:
        with st.expander(f'{x["Time (IST)"]} · {x["User"]} · {x["Action"]}'):
            st.write(x["Reference"])
            st.json(json.loads(x["Previous"]),expanded=False)
            st.caption("New value")
            st.json(json.loads(x["New"]),expanded=False)

def categories_ui(db,r):
    st.subheader("Menu categories")
    categories=db.categories(r)
    if categories:
        st.dataframe(pd.DataFrame([{"Category":c["name"],"Position":c["sort_order"],"Visible":bool(c["active"])} for c in categories]),hide_index=True,use_container_width=True)
    existing={c["name"]:c for c in categories}
    selected=st.selectbox("Manage category",["new",*existing],format_func=lambda x:"Add new category" if x=="new" else x)
    c=existing.get(selected,{})
    with st.form("category_form_"+selected):
        name=st.text_input("Category name",c.get("name",""),placeholder="e.g. Fish Specials")
        order=st.number_input("Display position (lower appears first)",0,10000,int(c.get("sort_order",len(categories)*10)))
        active=st.checkbox("Show on customer menu",value=bool(c.get("active",1)))
        submit=st.form_submit_button("Save category",type="primary")
    if submit:
        try: db.save_category(r,name,int(order),active,None if selected=="new" else selected)
        except RuleError as e: st.error(str(e))
        else: st.rerun()
    return categories

def payment_dashboard(db,r,day):
    st.subheader("Payment collections by method")
    s=db.payment_summary(r,day)
    st.caption("Development/demo figures only. Staff-entered and simulated payments are not bank-confirmed settlements.")
    a,b,c=st.columns(3)
    a.metric("Cash",money(s["methods"]["CASH"]))
    b.metric("Online · includes GPay",money(s["online"]))
    c.metric("Total collections",money(s["total"]))
    rows=[{"Payment method":PAYMENT_METHODS[k],"Collected (₹)":v/100} for k,v in s["methods"].items()]
    st.bar_chart(pd.DataFrame(rows),x="Payment method",y="Collected (₹)",color="#087F70")
    st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    a,b=st.columns(2)
    a.metric("Dine-in collected",money(s["dine_in"]))
    b.metric("Takeaway collected",money(s["takeaway"]))
    if s["difference"]: st.error("Reconciliation difference: "+money(s["difference"]))
    else: st.success("Collections reconcile with paid order totals.")
    if s["sources"]:
        st.caption("Recorded sources: "+" · ".join(f"{k.replace('_',' ').title()}: {money(v)}" for k,v in s["sources"].items()))
    st.download_button("Download payment summary",pd.DataFrame(rows).to_csv(index=False),f"payment-summary-{day}.csv","text/csv",key="payment_download_"+day)

def staff_payment_form(db,r,g):
    if g["status"]!="BILL_REQUESTED": return
    formkey="payment_parts_"+g["id"]+"_"+g["bill_request_id"]
    st.caption("Record a demo collection made at the counter. For a split bill, enter the exact amount per method.")
    if st.button("Confirm cash received (demo)",key="cash_"+g["id"]+"_"+g["bill_request_id"]):
        try: db.confirm_payment(r,g["id"],g["bill_request_id"],[("CASH",g["total_paise"])])
        except RuleError as e: st.error(str(e))
        else: st.rerun()
    with st.expander("Other payment method / split payment"):
        with st.form(formkey):
            values=[]
            for method in MANUAL_METHODS:
                amount=st.number_input(PAYMENT_METHODS[method]+" (₹)",min_value=0.0,step=1.0,format="%.2f",key=formkey+method)
                paise=int((Decimal(str(amount))*100).quantize(Decimal("1"),rounding=ROUND_HALF_UP))
                if paise: values.append((method,paise))
            ok=st.form_submit_button("Confirm recorded demo collection",type="primary")
        if ok:
            try: db.confirm_payment(r,g["id"],g["bill_request_id"],values)
            except RuleError as e: st.error(str(e))
            else: st.rerun()

def takeaway_collections(db,r):
    st.subheader("Takeaway counter collections")
    pending=db.pending_takeaways(r)
    if not pending:
        st.caption("No takeaway checkout awaiting payment.")
        return
    for o in pending:
        with st.expander(f'Order #{o["id"][:8].upper()} · {money(o["total_paise"])}'):
            st.caption("Demo record only. Confirm the order reference and payment with the guest before recording.")
            key="takeaway_collect_"+o["id"]
            with st.form(key):
                parts=[]
                for method in MANUAL_METHODS:
                    amount=st.number_input(PAYMENT_METHODS[method]+" (₹)",min_value=0.0,step=1.0,format="%.2f",key=key+method)
                    paise=int((Decimal(str(amount))*100).quantize(Decimal("1"),rounding=ROUND_HALF_UP))
                    if paise: parts.append((method,paise))
                submit=st.form_submit_button("Record demo takeaway payment",type="primary")
            if submit:
                try: db.confirm_takeaway_payment(r,o["id"],parts)
                except RuleError as e: st.error(str(e))
                else: st.rerun()

def filtered_menu(items,prefix):
    search=st.text_input("Search dishes",placeholder="Search biryani, fish, juice…",key=prefix+"_search").strip().casefold()
    cats=list(dict.fromkeys(m["category"] for m in items))
    cat=st.pills("Browse category",["All categories",*cats],default="All categories",selection_mode="single",key=prefix+"_category") or "All categories"
    diet=st.radio("Diet preference",["All","Veg","Non-veg","Vegan"],horizontal=True,key=prefix+"_diet")
    def allowed(m):
        d=m.get("diet","UNSPECIFIED")
        return (cat=="All categories" or m["category"]==cat) and (not search or search in (m["name"]+" "+m["description"]+" "+m["category"]).casefold()) and (diet=="All" or (diet=="Veg" and d in ("VEG","VEGAN")) or (diet=="Non-veg" and d=="NON_VEG") or (diet=="Vegan" and d=="VEGAN"))
    return [m for m in items if allowed(m)]

def dish_details(m):
    diet=m.get("diet","UNSPECIFIED")
    tag={"VEG":"🟢 Vegetarian","VEGAN":"🟢 Vegan","NON_VEG":"🔴 Non-vegetarian"}.get(diet)
    if tag: st.caption(tag)
    if m.get("featured"): st.caption("★ Restaurant recommended")
    st.write("**"+m["name"]+"**")
    st.markdown("**"+money(m["price_paise"])+"**")
    if m["description"]: st.caption(m["description"])

def set_menu_quantity(cartkey,item_id,widgetkey=None,value=None):
    cart=st.session_state.setdefault(cartkey,{})
    qty=int(st.session_state[widgetkey]) if widgetkey else value
    if qty: cart[item_id]=qty
    else: cart.pop(item_id,None)

def recommendations(items,cart,prefix,on_add):
    lookup={m["id"]:m for m in items if m["active"] and m["stock"]>0 and m.get("category_active",1)}
    suggested=[]
    for mid in cart:
        for candidate in lookup.get(mid,{}).get("recommend_ids",[]):
            if candidate in lookup and candidate not in cart and candidate not in suggested:
                suggested.append(candidate)
    if not suggested: return
    st.subheader("Goes well with your order")
    for mid in suggested[:5]:
        dish=lookup[mid]
        a,b=st.columns([2,1])
        a.write(f"**{dish['name']}** · {money(dish['price_paise'])}")
        b.button("Add side +",key=prefix+"_upsell_"+mid,on_click=on_add,args=(mid,),use_container_width=True)

def group_menu(items,prefix,render_photo):
    """Cart lives independently of visible widget state, including hidden categories."""
    cartkey=prefix+"_cart"
    cart=st.session_state.setdefault(cartkey,{})
    lookup={m["id"]:m for m in items}
    before=dict(cart)
    for k in list(cart):
        if k not in lookup: cart.pop(k)
        else: cart[k]=min(cart[k],lookup[k]["stock"],100)
    if before!=cart: st.warning("Availability changed. Review your cart.")
    st.subheader("Choose your food")
    st.caption("Browse the menu, add dishes, and review this separate order before sending it.")
    st.markdown(f"**🛒 {sum(cart.values())} item(s) · {money(sum(lookup[k]['price_paise']*q for k,q in cart.items()))}**")
    visible=filtered_menu(items,prefix)
    if not visible: st.info("No dishes match. Try another category or filter.")
    last=None
    for m in visible:
        if last!=m["category"]:
            last=m["category"];st.markdown("### "+last)
        with st.container(border=True,key=prefix+"_dish_"+m["id"]):
            info,picture=st.columns([2,1])
            with info: dish_details(m)
            with picture:
                render_photo(m)
                key=prefix+"_qty_"+m["id"]
                st.session_state[key]=cart.get(m["id"],0)
                st.number_input("Add / quantity",0,min(100,m["stock"]),key=key,label_visibility="collapsed",on_change=set_menu_quantity,args=(cartkey,m["id"],key))
                if not cart.get(m["id"]):
                    st.button("ADD +",key=prefix+"_add_"+m["id"],use_container_width=True,on_click=set_menu_quantity,args=(cartkey,m["id"],None,1))
    recommendations(items,cart,prefix,lambda mid:set_menu_quantity(cartkey,mid,None,1))
    with st.container(border=True,key=prefix+"_live_cart"):
        st.subheader(f"Your cart · {sum(cart.values())} item(s)")
        for k,q in cart.items():
            st.write(f"{q} × {lookup[k]['name']} · {money(lookup[k]['price_paise']*q)}")
        st.metric("Order subtotal",money(sum(lookup[k]["price_paise"]*q for k,q in cart.items())))
    return dict(cart)
