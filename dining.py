"""Dining group workflows; all mutations are transactional."""
import secrets
import json
import re
import string
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from store import Store, RuleError, ident, token, now, today, STAGES

FAMILY_JOIN_WINDOW = 300
FAMILY_JOIN_MAX_FAILURES = 5

ALLERGENS = ("Peanuts / tree nuts", "Milk / dairy", "Eggs", "Wheat / gluten", "Fish / shellfish")

class DiningStore(Store):
    @contextmanager
    def _read_snapshot(self):
        """All queries for a live display use one committed database snapshot.

        A cancellation can move a ticket from active to cancelled while another
        device polls. PostgreSQL's default READ COMMITTED and SQLite's implicit
        SELECT transactions otherwise allow a mixed, contradictory result.
        """
        with self.tx() as c:
            if self.url:
                self.q(c,"SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            else:
                self.q(c,"BEGIN")
            yield c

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
                    return self._group(c,tid,code)
            raise RuleError("Could not create group. Try again.")

    def family_number(self,tid,private_code):
        """Create/retrieve a short invitation without replacing the private group credential."""
        with self.tx(True) as c:
            t=self.one(c,"SELECT * FROM dining_tables WHERE id=?"+(" FOR UPDATE" if self.url else ""),(tid,))
            if not t: raise RuleError("Dining table unavailable.")
            g=self._group(c,tid,private_code,True)
            if g["status"]!="OPEN": raise RuleError("This family is no longer accepting guests.")
            existing=self.one(c,"SELECT code FROM family_invites WHERE group_id=?",(g["id"],))
            if existing: return existing["code"]
            for _ in range(30):
                code="".join(secrets.choice(string.ascii_uppercase) for _ in range(2))+"".join(secrets.choice(string.digits) for _ in range(2))
                if self.q(c,"INSERT INTO family_invites VALUES (?,?,?) ON CONFLICT DO NOTHING",(g["id"],tid,code)).rowcount:
                    return code
            raise RuleError("Could not create family number. Please retry.")

    def join_family(self,table_token,number):
        """Exchange a same-table invitation for an internal private group credential.

        Limit incorrect guesses persistently across phone sessions. Legacy long
        codes remain accepted, but short invitations are valid only while OPEN.
        """
        number=number.strip().upper()
        result=None
        with self.tx(True) as c:
            t=self.one(c,"SELECT * FROM dining_tables WHERE token=?"+(" FOR UPDATE" if self.url else ""),(table_token,))
            if not t or self.one(c,"SELECT table_id FROM takeaway_points WHERE table_id=?",(t["id"],)):
                raise RuleError("Dining group unavailable for this table.")
            tid=t["id"]
            ts=int(time.time())
            limit=self.one(c,"SELECT * FROM family_join_limits WHERE table_id=?",(tid,))
            start=limit["window_start"] if limit and ts-limit["window_start"]<FAMILY_JOIN_WINDOW else ts
            failures=limit["failures"] if limit and start==limit["window_start"] and ts-limit["window_start"]<FAMILY_JOIN_WINDOW else 0
            if failures>=FAMILY_JOIN_MAX_FAILURES:
                raise RuleError("Too many incorrect family numbers. Please try again in a few minutes or ask staff.")
            lock=" FOR UPDATE" if self.url else ""
            if re.fullmatch(r"[A-Z]{2}[0-9]{2}",number):
                invite=self.one(c,"SELECT group_id FROM family_invites WHERE table_id=? AND code=?",(tid,number))
                if invite:
                    result=self.one(c,"SELECT * FROM dining_groups WHERE id=? AND table_id=?"+lock,(invite["group_id"],tid))
                    if result and result["status"]!="OPEN": result=None
            elif re.fullmatch(r"[0-9A-F]{16}",number):
                result=self.one(c,"SELECT * FROM dining_groups WHERE table_id=? AND join_code=?"+lock,(tid,number))
                if result and result["status"]=="CLOSED": result=None
            if not result:
                self.q(c,"INSERT INTO family_join_limits VALUES (?,?,?) ON CONFLICT(table_id) DO UPDATE SET window_start=excluded.window_start,failures=excluded.failures",(tid,start,failures+1))
        if not result: raise RuleError("Family number not found for this table. Check with your group.")
        return result

    def group(self,tid,code):
        with self._read_snapshot() as c:
            g=self._group(c,tid,code)
            return self._with_orders(c,g)

    def _ticket_numbers(self,c,gid,persist=False):
        """Stable per-group sequence, including cancelled and older orders.

        Existing records without numbers get deterministic display positions;
        persist them under the group lock before allocating the next ticket.
        """
        rows=self.rows(c,"SELECT o.id,n.order_number FROM orders o LEFT JOIN dining_group_orders l ON l.order_id=o.id LEFT JOIN cancelled_group_orders x ON x.order_id=o.id LEFT JOIN dining_order_numbers n ON n.order_id=o.id WHERE l.group_id=? OR x.group_id=? ORDER BY o.created_at,o.id",(gid,gid))
        numbers={o["id"]:o["order_number"] for o in rows if o["order_number"] is not None}
        last=max(numbers.values(),default=0)
        for o in rows:
            if o["id"] not in numbers:
                last+=1
                numbers[o["id"]]=last
                if persist:
                    self.q(c,"INSERT INTO dining_order_numbers VALUES (?,?,?)",(o["id"],gid,last))
        return numbers

    def _with_orders(self,c,g):
        g["orders"]=self.rows(c,"SELECT o.*,a.acknowledged_at FROM orders o JOIN dining_group_orders l ON l.order_id=o.id LEFT JOIN order_allergies a ON a.order_id=o.id WHERE l.group_id=? ORDER BY o.created_at,o.id",(g["id"],))
        g["cancelled_orders"]=self.rows(c,"SELECT o.*,x.cancelled_at FROM orders o JOIN cancelled_group_orders x ON x.order_id=o.id WHERE x.group_id=? ORDER BY x.cancelled_at,o.id",(g["id"],))
        tickets=g["orders"]+g["cancelled_orders"]
        item_details=self._order_items_many(c,[o["id"] for o in tickets])
        for o in g["cancelled_orders"]: o["status"]="CANCELLED"
        numbers=self._ticket_numbers(c,g["id"])
        for o in tickets:
            o["order_number"]=numbers[o["id"]]
            o["items"]=item_details[o["id"]]
        g["orders"].sort(key=lambda o:o["order_number"])
        g["cancelled_orders"].sort(key=lambda o:o["order_number"])
        g["total_paise"]=sum(o["total_paise"] for o in g["orders"])
        g["bill_request_id"]=self._bill_request_id(c,g["id"])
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
            if self.one(c,"SELECT order_id FROM cancelled_group_orders WHERE order_id=?",(request_id,)):
                raise RuleError("That order was cancelled. Start a new order.")
            prev=self.one(c,"SELECT o.*,l.group_id FROM orders o JOIN dining_group_orders l ON l.order_id=o.id WHERE o.id=?",(request_id,))
            if prev:
                saved=self.rows(c,"SELECT item_id,qty FROM order_items WHERE order_id=?",(request_id,))
                a=self.one(c,"SELECT allergies,comment FROM order_allergies WHERE order_id=?",(request_id,))
                wanted={(mid,n,note.strip()) for mid,values in instructions.items() for n,note in enumerate(values,1) if note.strip()}
                stored={(x["item_id"],x["portion"],x["instruction"]) for x in self.rows(c,"SELECT item_id,portion,instruction FROM order_item_instructions WHERE order_id=?",(request_id,))}
                if wanted!=stored or prev["group_id"]!=g["id"] or {i["item_id"]:i["qty"] for i in saved}!=cart or a!={"allergies":allergies,"comment":comment}: raise RuleError("Request already used for another order.")
                return prev
            if g["status"]!="OPEN": raise RuleError("This group's bill is already requested or paid.")
            numbers=self._ticket_numbers(c,g["id"],persist=True)
            ticket=max(numbers.values(),default=0)+1
            items=[]
            for mid,qty in sorted(cart.items()):
                m=self.one(c,"SELECT * FROM menu WHERE id=? AND restaurant_id=? AND active=1",(mid,g["restaurant_id"]))
                if not m or not self.q(c,"UPDATE menu SET stock=stock-? WHERE id=? AND restaurant_id=? AND active=1 AND stock>=? AND NOT EXISTS (SELECT 1 FROM menu_categories mc WHERE mc.restaurant_id=menu.restaurant_id AND mc.name=menu.category AND mc.active=0)",(qty,mid,g["restaurant_id"],qty)).rowcount: raise RuleError("Stock changed; update your order.")
                items.append((mid,m["name"],qty,m["price_paise"]))
            total=sum(q*p for _,_,q,p in items)
            self.q(c,"INSERT INTO orders(id,restaurant_id,table_id,tracking_token,visit_id,party_size,created_at,payment_status,status,total_paise) VALUES (?,?,?,?,?,?,?,'PENDING','NEW',?)",(request_id,g["restaurant_id"],tid,token(),g["id"],g["party_size"],now(),total))
            for i in items: self.q(c,"INSERT INTO order_items VALUES (?,?,?,?,?)",(request_id,*i))
            for mid,notes in instructions.items():
                for n,note in enumerate(notes,1):
                    if note.strip(): self.q(c,"INSERT INTO order_item_instructions VALUES (?,?,?,?)",(request_id,mid,n,note.strip()))
            self.q(c,"INSERT INTO dining_group_orders VALUES (?,?)",(request_id,g["id"]))
            self.q(c,"INSERT INTO dining_order_numbers VALUES (?,?,?)",(request_id,g["id"],ticket))
            self.q(c,"INSERT INTO order_allergies(order_id,allergies,comment) VALUES (?,?,?)",(request_id,allergies,comment))
            self.q(c,"INSERT INTO order_events VALUES (?,?,?,?)",(ident(),request_id,"NEW",now()))
            return self.one(c,"SELECT * FROM orders WHERE id=?",(request_id,))

    def cancel_group_order(self,tid,code,oid):
        """Cancel a still-unacknowledged unpaid dine-in order exactly once.

        Keep the order and its items for audit. Detach the cancelled order from
        active billing and close its checkout so even older clients cannot pay it.
        Lock the same order row that kitchen advancement/acknowledgement uses.
        """
        with self.tx(True) as c:
            g=self._group(c,tid,code,True)
            if self.one(c,"SELECT order_id FROM cancelled_group_orders WHERE group_id=? AND order_id=?",(g["id"],oid)):
                return False
            if g["status"]!="OPEN": raise RuleError("This bill is already requested or paid.")
            lock=" FOR UPDATE" if self.url else ""
            o=self.one(c,"SELECT * FROM orders WHERE id=? AND restaurant_id=?"+lock,(oid,g["restaurant_id"]))
            link=self.one(c,"SELECT group_id FROM dining_group_orders WHERE order_id=?",(oid,))
            if not o or not link or link["group_id"]!=g["id"]:
                raise RuleError("Order unavailable in your family group.")
            a=self.one(c,"SELECT acknowledged_at FROM order_allergies WHERE order_id=?",(oid,))
            if o["status"]!="NEW" or o["payment_status"]!="PENDING" or (a and a["acknowledged_at"]):
                raise RuleError("The kitchen has already acknowledged or started this order. Please contact staff.")
            self._cancel_ticket_rows(c,g,oid,True)
            return True

    def _cancel_ticket_rows(self,c,g,oid,restock):
        if restock:
            for i in self.rows(c,"SELECT item_id,qty FROM order_items WHERE order_id=? ORDER BY item_id",(oid,)):
                if self.q(c,"UPDATE menu SET stock=stock+? WHERE id=? AND restaurant_id=?",(i["qty"],i["item_id"],g["restaurant_id"])).rowcount!=1:
                    raise RuleError("Could not restore stock; please contact staff.")
        ts=now()
        self.q(c,"INSERT INTO cancelled_group_orders VALUES (?,?,?)",(oid,g["id"],ts))
        self.q(c,"INSERT INTO closed_checkouts VALUES (?) ON CONFLICT(order_id) DO NOTHING",(oid,))
        self.q(c,"UPDATE orders SET status='AWAITING_PAYMENT',payment_status='FAILED' WHERE id=?",(oid,))
        self.q(c,"DELETE FROM dining_group_orders WHERE order_id=?",(oid,))
        self.q(c,"INSERT INTO order_events VALUES (?,?,?,?)",(ident(),oid,"CANCELLED",ts))

    def request_bill(self,tid,code,method):
        if method not in ("CASH","ONLINE_TEST"): raise RuleError("Choose a payment method.")
        with self.tx(True) as c:
            g=self._group(c,tid,code,True)
            if g["status"]=="BILL_REQUESTED" and g["payment_method"]==method: return
            if g["status"]!="OPEN": raise RuleError("Bill already requested.")
            g=self._with_orders(c,g)
            if not g["orders"] or any(o["status"]!="SERVED" for o in g["orders"]): raise RuleError("Request the bill after all orders are served.")
            self.q(c,"UPDATE dining_groups SET status='BILL_REQUESTED',payment_method=? WHERE id=?",(method,g["id"]))
            self.q(c,"INSERT INTO dining_bill_requests VALUES (?,?) ON CONFLICT(group_id) DO UPDATE SET request_id=excluded.request_id",(g["id"],ident()))

    def _bill_request_id(self,c,gid):
        saved=self.one(c,"SELECT request_id FROM dining_bill_requests WHERE group_id=?",(gid,))
        return saved["request_id"] if saved else "legacy"

    def reopen_bill(self,tid,code,expected_request):
        """Reopen an unpaid requested bill; never change a paid/closed bill."""
        with self.tx(True) as c:
            g=self._group(c,tid,code,True)
            if g["status"]!="BILL_REQUESTED" or self._bill_request_id(c,g["id"])!=expected_request:
                raise RuleError("This bill has changed or already been paid. Refresh and ask staff if needed.")
            self.q(c,"UPDATE dining_groups SET status='OPEN',payment_method=NULL WHERE id=?",(g["id"],))
            self.q(c,"DELETE FROM dining_bill_requests WHERE group_id=?",(g["id"],))

    def _pay(self,c,g,method,expected_request=None):
        if expected_request is not None and self._bill_request_id(c,g["id"])!=expected_request:
            raise RuleError("The bill changed. Refresh and confirm the current amount.")
        if g["status"] in ("PAID","CLOSED") and g["payment_method"]==method: return
        if g["status"]!="BILL_REQUESTED" or g["payment_method"]!=method: raise RuleError("No matching bill request.")
        ref=method.lower()+"_"+ident()
        ts=now()
        self.q(c,"UPDATE orders SET payment_status='PAID',paid_at=?,business_date=?,payment_ref=? || id WHERE id IN (SELECT order_id FROM dining_group_orders WHERE group_id=?) AND payment_status='PENDING'",(ts,today(),ref+"_",g["id"]))
        self.q(c,"UPDATE dining_groups SET status='PAID',paid_at=?,payment_ref=? WHERE id=?",(ts,ref,g["id"]))

    def simulate_group_payment(self,tid,code,expected_request=None):
        with self.tx(True) as c: self._pay(c,self._group(c,tid,code,True),"ONLINE_TEST",expected_request)

    def confirm_cash(self,r,gid,expected_request=None):
        with self.tx(True) as c:
            g=self.one(c,"SELECT * FROM dining_groups WHERE id=? AND restaurant_id=?"+(" FOR UPDATE" if self.url else ""),(gid,r))
            if not g: raise RuleError("Dining group unavailable.")
            self._pay(c,g,"CASH",expected_request)

    def close_group(self,r,gid):
        with self.tx(True) as c:
            g=self.one(c,"SELECT * FROM dining_groups WHERE id=? AND restaurant_id=?"+(" FOR UPDATE" if self.url else ""),(gid,r))
            if not g or (g["status"]!="PAID" and (g["status"]!="OPEN" or self.one(c,"SELECT order_id FROM dining_group_orders WHERE group_id=?",(gid,)))): raise RuleError("Only paid or empty open groups may be cleared.")
            self.q(c,"UPDATE dining_groups SET status='CLOSED' WHERE id=?",(gid,))
            self.q(c,"DELETE FROM family_invites WHERE group_id=?",(gid,))

    def staff_groups(self,r,day=None):
        with self._read_snapshot() as c:
            sql="SELECT g.*,t.label FROM dining_groups g JOIN dining_tables t ON t.id=g.table_id WHERE g.restaurant_id=? AND "
            if day:
                sql+="(g.status<>'CLOSED' OR (g.paid_at IS NOT NULL AND EXISTS (SELECT 1 FROM orders o WHERE o.restaurant_id=g.restaurant_id AND o.visit_id=g.id AND o.business_date=?)))"
                params=(r,day)
            else:
                sql+="g.status<>'CLOSED'"
                params=(r,)
            groups=self.rows(c,sql+" ORDER BY g.created_at DESC",params)
            return [self._with_orders(c,g) for g in groups]

    def kitchen_orders(self,r):
        with self._read_snapshot() as c:
            orders=self.rows(c,"SELECT o.*,t.label,p.collection_token,l.group_id,a.allergies,a.comment,a.acknowledged_at FROM orders o JOIN dining_tables t ON t.id=o.table_id LEFT JOIN takeaway_order_tokens p ON p.order_id=o.id LEFT JOIN dining_group_orders l ON l.order_id=o.id LEFT JOIN order_allergies a ON a.order_id=o.id WHERE o.restaurant_id=? AND o.status IN ('NEW','PREPARING','READY') AND (o.payment_status='PAID' OR l.group_id IS NOT NULL) ORDER BY o.created_at",(r,))
            numbers={}
            item_details=self._order_items_many(c,[o["id"] for o in orders])
            for o in orders:
                gid=o.get("group_id")
                if gid:
                    if gid not in numbers: numbers[gid]=self._ticket_numbers(c,gid)
                    o["order_number"]=numbers[gid][o["id"]]
                self._order_label(o)
                o["items"]=item_details[o["id"]]
                o["allergies"]=json.loads(o["allergies"] or "[]")
            return orders

    def stats(self,r,day):
        """Selected-date collections and cancellation history, plus current outstanding.

        Fetch paid and unpaid records in the same snapshot so payment cannot
        appear in both buckets during a dashboard refresh. Current outstanding
        deliberately includes unpaid groups from earlier days.
        """
        start=datetime.fromisoformat(day).replace(tzinfo=ZoneInfo("Asia/Kolkata")).astimezone(timezone.utc)
        end=start+timedelta(days=1)
        with self._read_snapshot() as c:
            stats=self._stats_from_orders(self._paid_orders(c,r,day))
            pending=self.rows(c,"SELECT o.*,t.label,l.group_id,g.status AS bill_status FROM orders o JOIN dining_group_orders l ON l.order_id=o.id JOIN dining_groups g ON g.id=l.group_id JOIN dining_tables t ON t.id=o.table_id WHERE o.restaurant_id=? AND o.payment_status='PENDING' AND g.status IN ('OPEN','BILL_REQUESTED') ORDER BY o.created_at,o.id",(r,))
            cancelled=self.rows(c,"SELECT o.*,t.label,x.group_id,x.cancelled_at FROM orders o JOIN cancelled_group_orders x ON x.order_id=o.id JOIN dining_tables t ON t.id=o.table_id WHERE o.restaurant_id=? AND x.cancelled_at>=? AND x.cancelled_at<? ORDER BY x.cancelled_at,o.id",(r,start.isoformat(timespec="seconds"),end.isoformat(timespec="seconds")))
            numbers={}
            item_details=self._order_items_many(c,[o["id"] for o in pending+cancelled])
            for o in pending+cancelled:
                gid=o["group_id"]
                if gid not in numbers: numbers[gid]=self._ticket_numbers(c,gid)
                o["order_number"]=numbers[gid][o["id"]]
                o["items"]=item_details[o["id"]]
            for o in cancelled: o["status"]="CANCELLED"
            stats.update(pending_records=pending,pending_total=sum(o["total_paise"] for o in pending),
                         pending_groups=len({o["group_id"] for o in pending}),
                         cancelled_records=cancelled,cancelled_total=sum(o["total_paise"] for o in cancelled))
            return stats

    def kitchen_group_totals(self,r):
        """One subtotal per dining group, including served tickets, never cancelled ones."""
        with self.tx() as c:
            return self.rows(c,"SELECT g.id,g.status,t.label,f.code AS family_number,COUNT(o.id) AS order_count,SUM(o.total_paise) AS total_paise FROM dining_groups g JOIN dining_tables t ON t.id=g.table_id JOIN dining_group_orders l ON l.group_id=g.id JOIN orders o ON o.id=l.order_id LEFT JOIN family_invites f ON f.group_id=g.id WHERE g.restaurant_id=? AND g.status IN ('OPEN','BILL_REQUESTED') GROUP BY g.id,g.status,t.label,f.code ORDER BY t.label,g.id",(r,))

    def acknowledge_allergy(self,r,oid):
        with self.tx(True) as c:
            o=self.one(c,"SELECT * FROM orders WHERE id=? AND restaurant_id=?"+(" FOR UPDATE" if self.url else ""),(oid,r))
            if not o or o["status"]!="NEW" or self.one(c,"SELECT order_id FROM cancelled_group_orders WHERE order_id=?",(oid,)):
                raise RuleError("Already acknowledged or unavailable.")
            if not self.q(c,"UPDATE order_allergies SET acknowledged_at=? WHERE order_id=? AND acknowledged_at IS NULL",(now(),oid)).rowcount: raise RuleError("Already acknowledged or unavailable.")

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
