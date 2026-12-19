"""Dining group workflows; all mutations are transactional."""
import secrets
import json
import re
import string
import time
from store import Store, RuleError, ident, token, now, today, STAGES
from datetime import datetime, timezone

ALLERGENS = ("Peanuts / tree nuts", "Milk / dairy", "Eggs", "Wheat / gluten", "Fish / shellfish")

class DiningStore(Store):
    def _table_lock(self,c,tid,r):
        t=self.one(c,"SELECT * FROM dining_tables WHERE id=? AND restaurant_id=?"+(" FOR UPDATE" if self.url else ""),(tid,r))
        if not t or self.one(c,"SELECT table_id FROM takeaway_points WHERE table_id=?",(tid,)):
            raise RuleError("Unknown dine-in table.")
        return t

    def _group(self,c,tid,code,lock=False):
        g=self.one(c,"SELECT g.* FROM dining_groups g WHERE g.join_code=? AND (g.table_id=? OR EXISTS (SELECT 1 FROM dining_group_tables a WHERE a.group_id=g.id AND a.table_id=?))"+(" FOR NO KEY UPDATE OF g" if lock and self.url else ""),(code.strip().upper(),tid,tid))
        if not g: raise RuleError("Dining group not found for this table.")
        return g

    def _seats(self,c,tid):
        cap=self.one(c,"SELECT capacity FROM table_seat_capacity WHERE table_id=?",(tid,))
        used=self.one(c,"SELECT COALESCE(SUM(party_size),0) AS n FROM dining_groups WHERE table_id=? AND status<>'CLOSED'",(tid,))["n"]
        extra=self.one(c,"SELECT COALESCE(SUM(a.party_size),0) AS n FROM dining_group_tables a JOIN dining_groups g ON g.id=a.group_id WHERE a.table_id=? AND g.status<>'CLOSED'",(tid,))["n"]
        return {"capacity":cap["capacity"] if cap else 0,"occupied":used+extra}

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
                code=secrets.token_hex(16).upper()
                if self.q(c,"INSERT INTO dining_groups(id,restaurant_id,table_id,join_code,party_size,status,created_at) VALUES (?,?,?,?,?,'OPEN',?) ON CONFLICT(join_code) DO NOTHING",(request_id,r,tid,code,party,now())).rowcount:
                    g=self._group(c,tid,code)
                    self._ensure_invite(c,g)
                    return g
            raise RuleError("Could not create group. Try again.")

    def _ensure_invite(self,c,g):
        existing=self.one(c,"SELECT short_code FROM dining_group_codes WHERE group_id=?",(g["id"],))
        if existing: return existing["short_code"]
        if g["status"]!="OPEN": return None
        for _ in range(64):
            short="".join(secrets.choice(string.ascii_uppercase) for _ in range(2))+f"{secrets.randbelow(1000):03d}"
            if self.q(c,"INSERT INTO dining_group_codes VALUES (?,?,?) ON CONFLICT(restaurant_id,short_code) DO NOTHING",(g["id"],g["restaurant_id"],short)).rowcount:
                return short
        raise RuleError("Could not allocate a family code. Try again.")

    def invite_code(self,tid,secret):
        with self.tx(True) as c:
            g=self._group(c,tid,secret,True)
            return self._ensure_invite(c,g) if g["status"]=="OPEN" else None

    def request_join(self,tid,r,short,party):
        """Short code is only a request locator, never a credential."""
        if type(party)!=int or not 1<=party<=30: raise RuleError("Choose a valid party size.")
        short=short.strip().upper()
        stamped=int(time.time())
        failure=None
        result=None
        with self.tx(True) as c:
            self._table_lock(c,tid,r)
            attempts=self.one(c,"SELECT * FROM dining_join_attempts WHERE table_id=?",(tid,))
            if attempts and stamped-attempts["window_start"]<300:
                start=attempts["window_start"]
                count=attempts["attempts"]
            else:
                start,count=stamped,0
            if count>=5:
                failure="Too many join attempts at this table. Wait five minutes or ask staff."
            else:
                self.q(c,"INSERT INTO dining_join_attempts VALUES (?,?,?) ON CONFLICT(table_id) DO UPDATE SET window_start=excluded.window_start,attempts=excluded.attempts",(tid,start,count+1))
                g=self.one(c,"SELECT g.* FROM dining_group_codes i JOIN dining_groups g ON g.id=i.group_id WHERE i.restaurant_id=? AND i.short_code=? AND g.status='OPEN'",(r,short)) if re.fullmatch(r"[A-Z]{2}[0-9]{3}",short) else None
                if not g:
                    failure="Family code unavailable. Check the code with your family."
                else:
                    result=token()
                    self.q(c,"INSERT INTO dining_join_requests VALUES (?,?,?,?,?,'PENDING')",(result,g["id"],tid,party,stamped+600))
        # Commit attempts even for invalid guesses.
        if failure: raise RuleError(failure)
        return result

    def pending_joins(self,tid,secret):
        with self.tx() as c:
            g=self._group(c,tid,secret)
            if g["status"]!="OPEN": return []
            return self.rows(c,"SELECT j.id,j.table_id,j.party_size,t.label FROM dining_join_requests j JOIN dining_tables t ON t.id=j.table_id WHERE j.group_id=? AND j.status='PENDING' AND j.expires_at>? ORDER BY j.expires_at,j.id",(g["id"],int(time.time())))

    def resolve_join(self,tid,secret,request_id,approve):
        with self.tx(True) as c:
            g=self._group(c,tid,secret,True)
            j=self.one(c,"SELECT * FROM dining_join_requests WHERE id=? AND group_id=?",(request_id,g["id"]))
            if not j or j["status"]!="PENDING" or j["expires_at"]<=int(time.time()) or g["status"]!="OPEN":
                raise RuleError("Join request is no longer available.")
            if approve and j["table_id"]!=g["table_id"]:
                # Group lock serializes approvals and bill requests; table lock serializes seat allocation.
                self._table_lock(c,j["table_id"],g["restaurant_id"])
                existing=self.one(c,"SELECT party_size FROM dining_group_tables WHERE group_id=? AND table_id=?",(g["id"],j["table_id"]))
                if not existing:
                    seats=self._seats(c,j["table_id"])
                    total=self.one(c,"SELECT COALESCE(SUM(party_size),0) AS n FROM dining_group_tables WHERE group_id=?",(g["id"],))["n"]+g["party_size"]
                    if j["party_size"]>seats["capacity"]-seats["occupied"] or total+j["party_size"]>30:
                        raise RuleError("Not enough seats for this family at the selected table (maximum 30 group guests).")
                    self.q(c,"INSERT INTO dining_group_tables VALUES (?,?,?)",(g["id"],j["table_id"],j["party_size"]))
                elif j["party_size"]>existing["party_size"]:
                    raise RuleError("This table already has a smaller family reservation; ask staff to help.")
            elif approve and j["party_size"]>g["party_size"]:
                raise RuleError("This table already has a smaller family reservation; ask staff to help.")
            self.q(c,"UPDATE dining_join_requests SET status=? WHERE id=?",("APPROVED" if approve else "REJECTED",request_id))

    def cancel_join(self,tid,request_id):
        with self.tx(True) as c:
            self.q(c,"UPDATE dining_join_requests SET status='REJECTED' WHERE id=? AND table_id=? AND status='PENDING'",(request_id,tid))

    def join_status(self,tid,request_id):
        """Only the originating phone knows the unguessable request token."""
        with self.tx() as c:
            j=self.one(c,"SELECT j.status,j.expires_at,g.status AS group_status,g.join_code FROM dining_join_requests j JOIN dining_groups g ON g.id=j.group_id WHERE j.id=? AND j.table_id=?",(request_id,tid))
            if not j or j["expires_at"]<=int(time.time()) or j["group_status"]!="OPEN":
                return {"status":"EXPIRED"}
            return {"status":j["status"],**({"join_code":j["join_code"]} if j["status"]=="APPROVED" else {})}

    def group(self,tid,code):
        with self.tx() as c:
            g=self._group(c,tid,code)
            return self._with_orders(c,g)

    def _with_orders(self,c,g):
        g["orders"]=self.rows(c,"SELECT o.*,t.label FROM orders o JOIN dining_group_orders l ON l.order_id=o.id JOIN dining_tables t ON t.id=o.table_id WHERE l.group_id=? ORDER BY o.created_at,o.id",(g["id"],))
        primary=self.one(c,"SELECT label FROM dining_tables WHERE id=?",(g["table_id"],))
        g["tables"]=[{"table_id":g["table_id"],"label":primary["label"],"party_size":g["party_size"]}]+self.rows(c,"SELECT a.table_id,a.party_size,t.label FROM dining_group_tables a JOIN dining_tables t ON t.id=a.table_id WHERE a.group_id=? ORDER BY t.label",(g["id"],))
        g["total_guests"]=sum(t["party_size"] for t in g["tables"])
        invite=self.one(c,"SELECT short_code FROM dining_group_codes WHERE group_id=?",(g["id"],))
        g["short_code"]=invite["short_code"] if invite else None
        for o in g["orders"]: o["items"]=self._order_items(c,o["id"])
        for number,o in enumerate(g["orders"],1):
            o["ticket_number"]=number
        # Orders—not visits, guests, or line-item joins—are the monetary ledger.
        g["total_paise"]=sum(o["total_paise"] for o in g["orders"])
        g["collected_paise"]=sum(o["total_paise"] for o in g["orders"] if o["payment_status"]=="PAID")
        g["pending_paise"]=sum(o["total_paise"] for o in g["orders"] if o["payment_status"]=="PENDING")
        return g

    def submit_group_order(self,tid,code,cart,request_id,allergies=(),comment="",instructions=None):
        if not cart or any(type(q)!=int or not 1<=q<=100 for q in cart.values()): raise RuleError("Choose at least one available item.")
        if not isinstance(allergies,(list,tuple)) or not set(allergies)<=set(ALLERGENS): raise RuleError("Invalid allergy options.")
        if not isinstance(comment,str) or len(comment)>500: raise RuleError("Use up to 500 characters.")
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
                saved_notes=self.rows(c,"SELECT item_id,portion,instruction FROM order_item_instructions WHERE order_id=? ORDER BY item_id,portion",(request_id,))
                requested_notes=[{"item_id":mid,"portion":n,"instruction":note.strip()} for mid,notes in sorted(instructions.items()) for n,note in enumerate(notes,1) if note.strip()]
                if prev["group_id"]!=g["id"] or prev["table_id"]!=tid or {i["item_id"]:i["qty"] for i in saved}!=cart or a!={"allergies":allergies,"comment":comment} or saved_notes!=requested_notes: raise RuleError("Request already used for another order.")
                return prev
            if g["status"]!="OPEN": raise RuleError("This group's bill is already requested or paid.")
            items=[]
            for mid,qty in sorted(cart.items()):
                m=self.one(c,"SELECT * FROM menu WHERE id=? AND restaurant_id=? AND active=1",(mid,g["restaurant_id"]))
                if not m or not self.q(c,"UPDATE menu SET stock=stock-? WHERE id=? AND restaurant_id=? AND active=1 AND stock>=?",(qty,mid,g["restaurant_id"],qty)).rowcount: raise RuleError("Stock changed; update your order.")
                items.append((mid,m["name"],qty,m["price_paise"]))
            total=sum(q*p for _,_,q,p in items)
            guests=g["party_size"]+self.one(c,"SELECT COALESCE(SUM(party_size),0) AS n FROM dining_group_tables WHERE group_id=?",(g["id"],))["n"]
            self.q(c,"INSERT INTO orders(id,restaurant_id,table_id,tracking_token,visit_id,party_size,created_at,payment_status,status,total_paise) VALUES (?,?,?,?,?,?,?,'PENDING','NEW',?)",(request_id,g["restaurant_id"],tid,token(),g["id"],guests,datetime.now(timezone.utc).isoformat(timespec="microseconds"),total))
            for i in items: self.q(c,"INSERT INTO order_items VALUES (?,?,?,?,?)",(request_id,*i))
            for mid,notes in instructions.items():
                for n,note in enumerate(notes,1):
                    if note.strip(): self.q(c,"INSERT INTO order_item_instructions VALUES (?,?,?,?)",(request_id,mid,n,note.strip()))
            self.q(c,"INSERT INTO dining_group_orders VALUES (?,?)",(request_id,g["id"]))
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
            self.q(c,"DELETE FROM dining_group_codes WHERE group_id=?",(gid,))

    def _staff_groups(self,c,r,day):
        groups=self.rows(c,"SELECT g.*,t.label FROM dining_groups g JOIN dining_tables t ON t.id=g.table_id WHERE g.restaurant_id=? AND (g.status<>'CLOSED' OR EXISTS (SELECT 1 FROM dining_group_orders l JOIN orders o ON o.id=l.order_id WHERE l.group_id=g.id AND o.payment_status='PAID' AND o.business_date=?)) ORDER BY g.created_at DESC,g.id",(r,day))
        result=[]
        for g in groups:
            g=self._with_orders(c,g)
            g["on_selected_date"]=any(o["payment_status"]=="PAID" and o["business_date"]==day for o in g["orders"])
            if g["status"]!="CLOSED" or g["on_selected_date"]:
                result.append(g)
        return result

    def staff_groups(self,r,day=None):
        with self.tx() as c:
            return self._staff_groups(c,r,day)

    def report_activity(self,r,day):
        """A single snapshot: paid on selected business date plus all open receivables.

        Unpaid legacy checkout drafts are excluded; only submitted dining group
        orders are receivables. No mutation, migration, or historic rewrite.
        """
        with self.tx() as c:
            records=self.rows(c,"SELECT o.*,t.label,p.collection_token,l.group_id FROM orders o JOIN dining_tables t ON t.id=o.table_id LEFT JOIN takeaway_order_tokens p ON p.order_id=o.id LEFT JOIN dining_group_orders l ON l.order_id=o.id WHERE o.restaurant_id=? AND ((o.payment_status='PAID' AND o.business_date=?) OR (o.payment_status='PENDING' AND l.group_id IS NOT NULL)) ORDER BY o.created_at,o.id",(r,day))
            for o in records:
                self._order_label(o)
                o["items"]=self._order_items(c,o["id"])
            groups=self._staff_groups(c,r,day)
        paid=[o for o in records if o["payment_status"]=="PAID"]
        pending=[o for o in records if o["payment_status"]=="PENDING"]
        return {"paid":paid,"pending":pending,"groups":groups,
                "collected_paise":sum(o["total_paise"] for o in paid),
                "pending_paise":sum(o["total_paise"] for o in pending)}

    def kitchen_orders(self,r):
        with self.tx() as c:
            orders=self.rows(c,"SELECT o.*,t.label,p.collection_token,l.group_id,i.short_code,a.allergies,a.comment,a.acknowledged_at FROM orders o JOIN dining_tables t ON t.id=o.table_id LEFT JOIN takeaway_order_tokens p ON p.order_id=o.id LEFT JOIN dining_group_orders l ON l.order_id=o.id LEFT JOIN order_allergies a ON a.order_id=o.id LEFT JOIN dining_group_codes i ON i.group_id=l.group_id WHERE o.restaurant_id=? AND o.status IN ('NEW','PREPARING','READY') AND (o.payment_status='PAID' OR l.group_id IS NOT NULL) ORDER BY o.created_at,o.id",(r,))
            for o in orders:
                self._order_label(o)
                o["items"]=self._order_items(c,o["id"])
                o["allergies"]=json.loads(o["allergies"] or "[]")
                if o["group_id"]:
                    # Include served tickets in numbering, so the reference does not shift.
                    o["ticket_number"]=self.one(c,"SELECT COUNT(*) AS n FROM orders x JOIN dining_group_orders l ON l.order_id=x.id WHERE l.group_id=? AND (x.created_at<? OR (x.created_at=? AND x.id<=?))",(o["group_id"],o["created_at"],o["created_at"],o["id"]))["n"]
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
