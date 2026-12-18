"""Dining group workflows; all mutations are transactional."""
import secrets
import json
from store import Store, RuleError, ident, token, now, today, STAGES

ALLERGENS = ("Peanuts / tree nuts", "Milk / dairy", "Eggs", "Wheat / gluten", "Fish / shellfish")

class DiningStore(Store):
    def _assign_ref(self,c,r,kind,entity_id):
        row=self.one(c,"INSERT INTO display_counters VALUES (?,?,1) ON CONFLICT(restaurant_id,kind) DO UPDATE SET last_number=display_counters.last_number+1 RETURNING last_number",(r,kind))
        self.q(c,"INSERT INTO display_refs VALUES (?,?,?,?)",(entity_id,r,kind,row["last_number"]))

    def _display_ref(self,c,entity_id,kind):
        row=self.one(c,"SELECT number FROM display_refs WHERE entity_id=? AND kind=?",(entity_id,kind))
        return f"{kind}{row['number']:04d}" if row else entity_id[:8].upper()

    def display_ref(self,entity_id,kind):
        with self.tx() as c: return self._display_ref(c,entity_id,kind)

    def _table_lock(self,c,tid,r):
        t=self.one(c,"SELECT * FROM dining_tables WHERE id=? AND restaurant_id=?"+(" FOR UPDATE" if self.url else ""),(tid,r))
        if not t or self.one(c,"SELECT table_id FROM takeaway_points WHERE table_id=?",(tid,)):
            raise RuleError("Unknown dine-in table.")
        return t

    def _group(self,c,tid,code,lock=False):
        g=self.one(c,"SELECT * FROM dining_groups WHERE table_id=? AND join_code=?"+(" FOR UPDATE" if lock and self.url else ""),(tid,code.strip().upper()))
        if not g: raise RuleError("Dining group not found for this table.")
        return g

    def _seats(self,c,tid):
        cap=self.one(c,"SELECT capacity FROM table_seat_capacity WHERE table_id=?",(tid,))
        used=self.one(c,"SELECT COALESCE(SUM(party_size),0) AS n FROM dining_groups WHERE table_id=? AND status<>'CLOSED'",(tid,))["n"]
        return {"capacity":cap["capacity"] if cap else 0,"occupied":used}

    def seats(self,tid):
        with self.tx() as c: return self._seats(c,tid)

    def set_capacity(self,r,tid,capacity):
        if type(capacity)!=int or not 1<=capacity<=30: raise RuleError("Choose 1–30 seats.")
        with self.tx(True) as c:
            self._table_lock(c,tid,r)
            if capacity<self._seats(c,tid)["occupied"]: raise RuleError("Capacity is below current occupancy.")
            self.q(c,"INSERT INTO table_seat_capacity VALUES (?,?) ON CONFLICT(table_id) DO UPDATE SET capacity=excluded.capacity",(tid,capacity))

    def create_group(self,tid,r,party,request_id):
        if type(party)!=int or not 1<=party<=30: raise RuleError("Choose a valid party size.")
        with self.tx(True) as c:
            self._table_lock(c,tid,r)
            prev=self.one(c,"SELECT * FROM dining_groups WHERE id=?",(request_id,))
            if prev:
                if (prev["table_id"],prev["party_size"])!=(tid,party): raise RuleError("Request already used.")
                return prev
            s=self._seats(c,tid)
            if party>s["capacity"]-s["occupied"]: raise RuleError("Not enough available seats; ask staff for assistance.")
            for _ in range(10):
                code=secrets.token_hex(8).upper()
                if self.q(c,"INSERT INTO dining_groups(id,restaurant_id,table_id,join_code,party_size,status,created_at) VALUES (?,?,?,?,?,'OPEN',?) ON CONFLICT(join_code) DO NOTHING",(request_id,r,tid,code,party,now())).rowcount:
                    self._assign_ref(c,r,"G",request_id)
                    return self._group(c,tid,code)
            raise RuleError("Could not create group. Try again.")

    def group(self,tid,code):
        with self.tx() as c:
            g=self._group(c,tid,code)
            return self._with_orders(c,g)

    def _with_orders(self,c,g):
        g["orders"]=self.rows(c,"SELECT o.* FROM orders o JOIN dining_group_orders l ON l.order_id=o.id WHERE l.group_id=? ORDER BY o.created_at,o.id",(g["id"],))
        g["display_ref"]=self._display_ref(c,g["id"],"G")
        for o in g["orders"]:
            o["items"]=self._order_items(c,o["id"])
            o["display_ref"]=self._display_ref(c,o["id"],"O")
        g["total_paise"]=sum(o["total_paise"] for o in g["orders"])
        g["paid_paise"]=sum(o["total_paise"] for o in g["orders"] if o["payment_status"]=="PAID")
        g["balance_paise"]=g["total_paise"]-g["paid_paise"]
        return g

    def submit_group_order(self,tid,code,cart,request_id,allergies=(),comment="",instructions=None, *, prepaid=False, expected_total=None):
        if not cart or any(type(q)!=int or not 1<=q<=100 for q in cart.values()): raise RuleError("Choose at least one available item.")
        if not isinstance(allergies,(list,tuple)) or not set(allergies)<=set(ALLERGENS): raise RuleError("Invalid allergy options.")
        if not isinstance(comment,str) or len(comment)>500: raise RuleError("Use up to 500 characters.")
        if type(prepaid) is not bool or (expected_total is not None and (type(expected_total) is not int or expected_total<0)) or (prepaid and expected_total is None): raise RuleError("Review the order total first.")
        allergies=json.dumps(sorted(set(allergies)))
        comment=comment.strip()
        instructions=instructions or {}
        if set(instructions)-set(cart) or any(not isinstance(v,(list,tuple)) or len(v)!=cart[k] or any(not isinstance(s,str) or len(s)>160 or any(ord(ch)<32 for ch in s) for s in v) for k,v in instructions.items()):
            raise RuleError("Invalid cooking instructions.")
        with self.tx(True) as c:
            g=self._group(c,tid,code,True)
            prev=self.one(c,"SELECT o.*,l.group_id FROM orders o JOIN dining_group_orders l ON l.order_id=o.id WHERE o.id=?",(request_id,))
            if prev:
                saved=self.rows(c,"SELECT item_id,qty FROM order_items WHERE order_id=?",(request_id,))
                a=self.one(c,"SELECT allergies,comment FROM order_allergies WHERE order_id=?",(request_id,))
                if prev["group_id"]!=g["id"] or {i["item_id"]:i["qty"] for i in saved}!=cart or a!={"allergies":allergies,"comment":comment}: raise RuleError("Request already used for another order.")
                mode=self.one(c,"SELECT prepaid FROM group_order_modes WHERE order_id=?",(request_id,))
                saved_notes=self.rows(c,"SELECT item_id,portion,instruction FROM order_item_instructions WHERE order_id=? ORDER BY item_id,portion",(request_id,))
                requested_notes=sorted((mid,n,note.strip()) for mid,notes in instructions.items() for n,note in enumerate(notes,1) if note.strip())
                if bool(mode and mode["prepaid"])!=prepaid or (expected_total is not None and prev["total_paise"]!=expected_total) or [(n["item_id"],n["portion"],n["instruction"]) for n in saved_notes]!=requested_notes: raise RuleError("Request already used for another checkout.")
                return prev
            if g["status"]!="OPEN": raise RuleError("This group's bill is already requested or paid.")
            items=[]
            for mid,qty in sorted(cart.items()):
                m=self.one(c,"SELECT * FROM menu WHERE id=? AND restaurant_id=? AND active=1"+(" FOR UPDATE" if self.url else ""),(mid,g["restaurant_id"]))
                if not m or not self.q(c,"UPDATE menu SET stock=stock-? WHERE id=? AND restaurant_id=? AND active=1 AND stock>=?",(qty,mid,g["restaurant_id"],qty)).rowcount: raise RuleError("Stock changed; update your order.")
                items.append((mid,m["name"],qty,m["price_paise"]))
            total=sum(q*p for _,_,q,p in items)
            if expected_total is not None and total!=expected_total: raise RuleError("Prices changed. Review your cart and try again.")
            self.q(c,"INSERT INTO orders(id,restaurant_id,table_id,tracking_token,visit_id,party_size,created_at,payment_status,status,total_paise) VALUES (?,?,?,?,?,?,?,'PENDING','NEW',?)",(request_id,g["restaurant_id"],tid,token(),g["id"],g["party_size"],now(),total))
            for i in items: self.q(c,"INSERT INTO order_items VALUES (?,?,?,?,?)",(request_id,*i))
            for mid,notes in instructions.items():
                for n,note in enumerate(notes,1):
                    if note.strip(): self.q(c,"INSERT INTO order_item_instructions VALUES (?,?,?,?)",(request_id,mid,n,note.strip()))
            self.q(c,"INSERT INTO dining_group_orders VALUES (?,?)",(request_id,g["id"]))
            self.q(c,"INSERT INTO group_order_modes VALUES (?,?)",(request_id,int(prepaid)))
            self._assign_ref(c,g["restaurant_id"],"O",request_id)
            if prepaid:
                self.q(c,"UPDATE orders SET payment_status='PAID',payment_ref=?,paid_at=?,business_date=? WHERE id=?",("sim_"+ident(),now(),today(),request_id))
            self.q(c,"INSERT INTO order_allergies(order_id,allergies,comment) VALUES (?,?,?)",(request_id,allergies,comment))
            self.q(c,"INSERT INTO order_events VALUES (?,?,?,?)",(ident(),request_id,"NEW",now()))
            return self.one(c,"SELECT * FROM orders WHERE id=?",(request_id,))

    def request_bill(self,tid,code,method):
        if method not in ("CASH","ONLINE_TEST"): raise RuleError("Choose a payment method.")
        with self.tx(True) as c:
            g=self._group(c,tid,code,True)
            if g["status"]=="BILL_REQUESTED" and g["payment_method"]==method: return
            if g["status"]!="OPEN": raise RuleError("Bill already requested.")
            g=self._with_orders(c,g)
            if not g["orders"] or any(o["status"]!="SERVED" for o in g["orders"]): raise RuleError("Request the bill after all orders are served.")
            self.q(c,"UPDATE dining_groups SET status='BILL_REQUESTED',payment_method=? WHERE id=?",(method,g["id"]))
            if g["balance_paise"]==0:
                self._pay(c,self._group(c,tid,code,True),method)

    def _pay(self,c,g,method):
        if g["status"] in ("PAID","CLOSED") and g["payment_method"]==method: return
        if g["status"]!="BILL_REQUESTED" or g["payment_method"]!=method: raise RuleError("No matching bill request.")
        ref=method.lower()+"_"+ident()
        ts=now()
        self.q(c,"UPDATE orders SET payment_status='PAID',paid_at=?,business_date=?,payment_ref=? || id WHERE id IN (SELECT order_id FROM dining_group_orders WHERE group_id=?) AND payment_status='PENDING'",(ts,today(),ref+"_",g["id"]))
        self.q(c,"UPDATE dining_groups SET status='PAID',paid_at=?,payment_ref=? WHERE id=?",(ts,ref,g["id"]))

    def simulate_group_payment(self,tid,code):
        with self.tx(True) as c: self._pay(c,self._group(c,tid,code,True),"ONLINE_TEST")

    def confirm_cash(self,r,gid):
        with self.tx(True) as c:
            g=self.one(c,"SELECT * FROM dining_groups WHERE id=? AND restaurant_id=?"+(" FOR UPDATE" if self.url else ""),(gid,r))
            if not g: raise RuleError("Dining group unavailable.")
            self._pay(c,g,"CASH")

    def close_group(self,r,gid):
        with self.tx(True) as c:
            g=self.one(c,"SELECT * FROM dining_groups WHERE id=? AND restaurant_id=?"+(" FOR UPDATE" if self.url else ""),(gid,r))
            if not g or (g["status"]!="PAID" and (g["status"]!="OPEN" or self.one(c,"SELECT order_id FROM dining_group_orders WHERE group_id=?",(gid,)))): raise RuleError("Only paid or empty open groups may be cleared.")
            self.q(c,"UPDATE dining_groups SET status='CLOSED' WHERE id=?",(gid,))

    def staff_groups(self,r,day=None):
        with self.tx() as c:
            groups=self.rows(c,"SELECT g.*,t.label FROM dining_groups g JOIN dining_tables t ON t.id=g.table_id WHERE g.restaurant_id=? AND (g.status<>'CLOSED' OR g.paid_at IS NOT NULL) ORDER BY g.created_at DESC",(r,))
            return [self._with_orders(c,g) for g in groups if g["status"]!="CLOSED" or (day and g["paid_at"] and self.one(c,"SELECT id FROM orders WHERE visit_id=? AND business_date=?",(g["id"],day)))]

    def kitchen_orders(self,r):
        with self.tx() as c:
            orders=self.rows(c,"SELECT o.*,t.label,p.collection_token,l.group_id,g.party_size AS group_party_size,oref.number AS order_number,gref.number AS group_number,a.allergies,a.comment,a.acknowledged_at FROM orders o JOIN dining_tables t ON t.id=o.table_id LEFT JOIN takeaway_order_tokens p ON p.order_id=o.id LEFT JOIN dining_group_orders l ON l.order_id=o.id LEFT JOIN dining_groups g ON g.id=l.group_id LEFT JOIN display_refs oref ON oref.entity_id=o.id AND oref.kind='O' LEFT JOIN display_refs gref ON gref.entity_id=g.id AND gref.kind='G' LEFT JOIN order_allergies a ON a.order_id=o.id WHERE o.restaurant_id=? AND o.status IN ('NEW','PREPARING','READY') AND (o.payment_status='PAID' OR l.group_id IS NOT NULL) ORDER BY o.created_at",(r,))
            for o in orders:
                self._order_label(o)
                o["items"]=self._order_items(c,o["id"])
                o["allergies"]=json.loads(o["allergies"] or "[]")
                o["display_ref"]=f"O{o['order_number']:04d}" if o["order_number"] is not None else o["id"][:8].upper()
                o["group_display_ref"]=(f"G{o['group_number']:04d}" if o["group_number"] is not None else o["group_id"][:8].upper()) if o["group_id"] else None
            return orders

    def acknowledge_allergy(self,r,oid):
        with self.tx(True) as c:
            if not self.q(c,"UPDATE order_allergies SET acknowledged_at=? WHERE order_id IN (SELECT id FROM orders WHERE restaurant_id=? AND id=?) AND acknowledged_at IS NULL",(now(),r,oid)).rowcount: raise RuleError("Already acknowledged or unavailable.")

    def advance(self,r,oid,expected):
        if expected not in STAGES[:-1]: raise RuleError("Order cannot advance.")
        with self.tx(True) as c:
            o=self.one(c,"SELECT * FROM orders WHERE id=? AND restaurant_id=?"+(" FOR UPDATE" if self.url else ""),(oid,r))
            link=self.one(c,"SELECT group_id FROM dining_group_orders WHERE order_id=?",(oid,))
            if not o or o["status"]!=expected or (o["payment_status"]!="PAID" and not link): raise RuleError("Order unavailable or already updated.")
            a=self.one(c,"SELECT * FROM order_allergies WHERE order_id=?",(oid,))
            if a and (json.loads(a["allergies"]) or a["comment"]) and not a["acknowledged_at"]: raise RuleError("Acknowledge the allergy warning before advancing.")
            dest=STAGES[STAGES.index(expected)+1]
            self.q(c,"UPDATE orders SET status=? WHERE id=?",(dest,oid))
            self.q(c,"INSERT INTO order_events VALUES (?,?,?,?)",(ident(),oid,dest,now()))


    def pending_summary(self,r):
        """Current accepted but uncollected group orders, including earlier dates."""
        with self.tx() as c:
            rows=self.rows(c,"SELECT o.*,t.label,l.group_id FROM orders o JOIN dining_group_orders l ON l.order_id=o.id JOIN dining_tables t ON t.id=o.table_id WHERE o.restaurant_id=? AND o.payment_status='PENDING' AND o.status IN ('NEW','PREPARING','READY','SERVED') ORDER BY o.created_at,o.id",(r,))
            for o in rows: o["items"]=self._order_items(c,o["id"])
            return {"orders":len(rows),"groups":len({o["group_id"] for o in rows}),"balance":sum(o["total_paise"] for o in rows),"records":rows}
