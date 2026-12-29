"""Smart Dine data layer. All prices are integer paise; all dates use ISO text."""
import sqlite3
import secrets
from contextlib import contextmanager
from datetime import datetime, timezone, date, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from uuid import uuid4

STAGES = ("NEW", "PREPARING", "READY", "SERVED")
SERVICE_REASONS = ("Need drinking water", "Need cutlery", "Need to speak to staff", "Other assistance")
MAX_INSTRUCTION = 160
def ident():
    return uuid4().hex
def token():
    return secrets.token_urlsafe(24)
def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()

class RuleError(Exception):
    """An expected business-rule rejection."""

class Store:
    def __init__(self, url="", path="smart_dine_demo.db"):
        self.url, self.path = url, path
    @contextmanager
    def tx(self, write=False):
        if self.url:
            db_startup_step = "postgres_driver"
            import psycopg
            from psycopg.rows import dict_row
            db_startup_step = "postgres_connect"
            raw = psycopg.connect(self.url, row_factory=dict_row, connect_timeout=10)
        else:
            db_startup_step = "sqlite_connect"
            raw = sqlite3.connect(self.path, timeout=15)
            raw.row_factory = sqlite3.Row
            raw.execute("PRAGMA foreign_keys=ON")
            if write:
                raw.execute("BEGIN IMMEDIATE")
        try:
            if self.url:
                db_startup_step = "set_search_path"
                raw.execute("SET search_path TO smart_dine")
            db_startup_step = "transaction_body"
            yield raw
            db_startup_step = "transaction_commit"
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()
    def q(self, c, sql, params=()):
        return c.execute(sql.replace("?", "%s") if self.url else sql, params)
    def rows(self, c, sql, params=()):
        return [dict(r) for r in self.q(c,sql,params).fetchall()]
    def one(self, c, sql, params=()):
        r = self.q(c,sql,params).fetchone()
        return dict(r) if r else None
    def init(self, restaurant_id, name, seed=False):
        db_startup_step = "open_transaction"
        schema_statement = 0
        with self.tx(True) as c:
            if self.url:
                db_startup_step = "create_schema"
                self.q(c,"CREATE SCHEMA IF NOT EXISTS smart_dine")
            db_startup_step = "read_schema_file"
            for schema_statement, statement in enumerate(Path(__file__).with_name("schema.sql").read_text().split(";"), 1):
                if statement.strip():
                    db_startup_step = "execute_schema_statement"
                    self.q(c,statement)
            db_startup_step = "insert_restaurant"
            new = self.q(c,"INSERT INTO restaurants VALUES (?,?) ON CONFLICT(id) DO NOTHING",(restaurant_id,name)).rowcount
            if new and seed:
                db_startup_step = "seed_tables"
                for n in range(1,7):
                    self.q(c,"INSERT INTO dining_tables VALUES (?,?,?,?)",(ident(),restaurant_id,f"Table {n:02d}",token()))
                db_startup_step = "seed_menu"
                for name,cat,desc,price,stock in [
                    ("Paneer Tikka","Starters","Tandoor-grilled paneer, peppers & spices",22900,20),
                    ("Crispy Gobi","Starters","Golden cauliflower with house seasoning",15900,18),
                    ("Kerala Chicken Curry","Mains","Traditional coconut & spice curry",28900,15),
                    ("Malabar Biryani","Mains","Fragrant rice, herbs and slow-cooked chicken",29900,12),
                    ("Veg Fried Rice","Mains","Wok-tossed seasonal vegetables",18900,25),
                    ("Appam","Sides","Soft rice pancakes with crisp edges",2500,40),
                    ("Fresh Lime Soda","Drinks","Fresh lime, sparkling water",7900,30),
                    ("Chocolate Brownie","Desserts","Warm brownie with chocolate sauce",13900,10),
                ]:
                    self.q(c,"INSERT INTO menu VALUES (?,?,?,?,?,?,?,1)",(ident(),restaurant_id,name,cat,desc,price,stock))
            db_startup_step = "transaction_commit"
    def table(self, t):
        with self.tx() as c:
            return self.one(c,"SELECT t.*,r.name AS restaurant_name, CASE WHEN p.table_id IS NULL THEN 'DINE_IN' ELSE 'TAKEAWAY' END AS order_type FROM dining_tables t JOIN restaurants r ON r.id=t.restaurant_id LEFT JOIN takeaway_points p ON p.table_id=t.id WHERE t.token=?",(t,))
    def tables(self,r):
        with self.tx() as c:
            return self.rows(c,"SELECT t.* FROM dining_tables t LEFT JOIN takeaway_points p ON p.table_id=t.id WHERE t.restaurant_id=? AND p.table_id IS NULL ORDER BY t.label",(r,))
    def takeaway_point(self,r):
        """Provision one persistent, restaurant-specific QR without consuming a real table."""
        with self.tx(True) as c:
            lock=" FOR UPDATE" if self.url else ""
            if not self.one(c,"SELECT id FROM restaurants WHERE id=?"+lock,(r,)):
                raise RuleError("Restaurant not found.")
            existing=self.one(c,"SELECT t.* FROM takeaway_points p JOIN dining_tables t ON t.id=p.table_id WHERE p.restaurant_id=?",(r,))
            if existing: return existing
            tid=ident()
            # Avoid collisions with a real table whose owner already chose this name.
            label="Takeaway"
            n=2
            while self.one(c,"SELECT id FROM dining_tables WHERE restaurant_id=? AND label=?",(r,label)):
                label=f"Takeaway counter {n}"
                n+=1
            self.q(c,"INSERT INTO dining_tables VALUES (?,?,?,?)",(tid,r,label,token()))
            self.q(c,"INSERT INTO takeaway_points VALUES (?,?)",(r,tid))
            return self.one(c,"SELECT * FROM dining_tables WHERE id=?",(tid,))

    def service_request(self,table_token,reason):
        if reason not in SERVICE_REASONS: raise RuleError("Choose a valid assistance reason.")
        with self.tx(True) as c:
            lock=" FOR UPDATE" if self.url else ""
            t=self.one(c,"SELECT id FROM dining_tables WHERE token=?"+lock,(table_token,))
            if not t or self.one(c,"SELECT table_id FROM takeaway_points WHERE table_id=?",(t["id"],)):
                raise RuleError("The service bell is available for dine-in tables only.")
            active=self.one(c,"SELECT * FROM service_requests WHERE table_id=? AND status<>'RESOLVED'",(t["id"],))
            if active: return active
            request_id=ident()
            self.q(c,"INSERT INTO service_requests(id,table_id,reason,status,created_at) VALUES (?,?,?,'PENDING',?)",(request_id,t["id"],reason,now()))
            return self.one(c,"SELECT * FROM service_requests WHERE id=?",(request_id,))

    def service_status(self,table_token,request_id=None):
        with self.tx() as c:
            return self.one(c,"SELECT s.* FROM service_requests s JOIN dining_tables t ON t.id=s.table_id WHERE t.token=? AND "+
                ("(s.status<>'RESOLVED' OR s.id=?)" if request_id else "s.status<>'RESOLVED'")+
                " ORDER BY CASE WHEN s.status='RESOLVED' THEN 1 ELSE 0 END, s.created_at DESC LIMIT 1",
                (table_token,request_id) if request_id else (table_token,))

    def service_queue(self,r):
        with self.tx() as c:
            return self.rows(c,"SELECT s.*, t.label FROM service_requests s JOIN dining_tables t ON t.id=s.table_id WHERE t.restaurant_id=? AND s.status<>'RESOLVED' ORDER BY s.created_at,s.id",(r,))

    def advance_service(self,r,request_id,expected):
        stages={"PENDING":("ACKNOWLEDGED","acknowledged_at"),"ACKNOWLEDGED":("RESOLVED","resolved_at")}
        if expected not in stages: raise RuleError("Invalid assistance status.")
        status,field=stages[expected]
        with self.tx(True) as c:
            n=self.q(c,f"UPDATE service_requests SET status=?,{field}=? WHERE id=? AND status=? AND table_id IN (SELECT id FROM dining_tables WHERE restaurant_id=?)",(status,now(),request_id,expected,r)).rowcount
            if n!=1: raise RuleError("This request has already been updated or is unavailable.")

    def add_table(self,r,label):
        with self.tx(True) as c:
            self.q(c,"INSERT INTO dining_tables VALUES (?,?,?,?)",(ident(),r,label.strip(),token()))
    def menu(self,r,available=False,photos=False):
        with self.tx() as c:
            return self.rows(c,"SELECT m.*"+(",p.image_b64" if photos else "")+" FROM menu m"+(" LEFT JOIN menu_photos p ON p.item_id=m.id" if photos else "")+" WHERE m.restaurant_id=?"+(" AND m.active=1 AND m.stock>0" if available else "")+" ORDER BY m.category,m.name",(r,))
    def save_item(self,r,name,category,description,price,stock,item_id=None,active=True,photo_b64=None):
        if not name.strip() or not category.strip() or price<0 or (not item_id and stock<0):
            raise RuleError("Enter a name, category, non-negative price and stock.")
        with self.tx(True) as c:
            if item_id:
                count=self.q(c,"UPDATE menu SET name=?,category=?,description=?,price_paise=?,stock=stock+?,active=? WHERE restaurant_id=? AND id=? AND stock+?>=0",
                    (name,category,description,price,stock,int(active),r,item_id,stock)).rowcount
                if count!=1: raise RuleError("Menu item not found.")
            else:
                item_id=ident()
                self.q(c,"INSERT INTO menu VALUES (?,?,?,?,?,?,?,?)",(item_id,r,name,category,description,price,stock,int(active)))
            if photo_b64 == "":
                self.q(c,"DELETE FROM menu_photos WHERE item_id=?",(item_id,))
            elif photo_b64 is not None:
                self.q(c,"INSERT INTO menu_photos VALUES (?,?) ON CONFLICT(item_id) DO UPDATE SET image_b64=excluded.image_b64",(item_id,photo_b64))
            return item_id
    def set_stock(self,r,item_id,new_stock,expected_stock=None):
        """Set the exact stock count for one restaurant's menu item.

        The optional expected count protects against replacing a stock count
        changed by a concurrent order or another owner edit.
        """
        if isinstance(new_stock,bool) or not isinstance(new_stock,int) or new_stock<0 or new_stock>100000:
            raise RuleError("Stock must be a whole number between 0 and 100000.")
        if expected_stock is not None and (isinstance(expected_stock,bool) or not isinstance(expected_stock,int) or expected_stock<0):
            raise RuleError("Invalid previous stock count.")
        with self.tx(True) as c:
            if expected_stock is None:
                updated=self.q(c,"UPDATE menu SET stock=? WHERE restaurant_id=? AND id=?",(new_stock,r,item_id)).rowcount
            else:
                updated=self.q(c,"UPDATE menu SET stock=? WHERE restaurant_id=? AND id=? AND stock=?",
                    (new_stock,r,item_id,expected_stock)).rowcount
            if updated!=1:
                if not self.one(c,"SELECT id FROM menu WHERE restaurant_id=? AND id=?",(r,item_id)):
                    raise RuleError("Dish not found for this restaurant.")
                raise RuleError("Stock changed since this page loaded. Refresh and try again.")
            return new_stock

    def branding(self,r):
        with self.tx() as c:
            return self.one(c,"SELECT r.name, COALESCE(b.tagline,'') AS tagline, COALESCE(b.logo_b64,'') AS logo_b64 FROM restaurants r LEFT JOIN restaurant_branding b ON b.restaurant_id=r.id WHERE r.id=?",(r,))
    def save_branding(self,r,name,tagline,logo_b64=None):
        name,tagline=name.strip(),tagline.strip()
        if not name or len(name)>100 or len(tagline)>160:
            raise RuleError("Enter a restaurant name (up to 100 characters) and a tagline (up to 160).")
        with self.tx(True) as c:
            if self.q(c,"UPDATE restaurants SET name=? WHERE id=?",(name,r)).rowcount!=1:
                raise RuleError("Restaurant not found.")
            previous=self.one(c,"SELECT logo_b64 FROM restaurant_branding WHERE restaurant_id=?",(r,))
            logo=logo_b64 if logo_b64 is not None else (previous or {}).get("logo_b64","")
            self.q(c,"INSERT INTO restaurant_branding VALUES (?,?,?) ON CONFLICT(restaurant_id) DO UPDATE SET tagline=excluded.tagline,logo_b64=excluded.logo_b64",(r,tagline,logo))
    def checkout(self, table_token, cart, visit_id, party, request_id, instructions=None):
        if not cart or not 1<=party<=30 or any(type(q)!=int or q<1 or q>100 for q in cart.values()):
            raise RuleError("Choose valid quantities and party size.")
        instructions={} if instructions is None else instructions
        if not isinstance(instructions,dict) or set(instructions)-set(cart):
            raise RuleError("Cooking instructions must belong to items in this cart.")
        notes=[]
        for item_id,values in sorted(instructions.items()):
            if not isinstance(values,(list,tuple)) or len(values)!=cart[item_id]:
                raise RuleError("Enter one instruction per portion.")
            for portion,value in enumerate(values,1):
                if not isinstance(value,str) or len(value)>MAX_INSTRUCTION or any(ord(ch)<32 for ch in value):
                    raise RuleError("Each cooking instruction must be plain text, up to 160 characters.")
                if value.strip(): notes.append((item_id,portion,value.strip()))
        with self.tx(True) as c:
            t=self.one(c,"SELECT * FROM dining_tables WHERE token=?",(table_token,))
            if not t: raise RuleError("Invalid table QR.")
            r=t["restaurant_id"]
            takeaway=bool(self.one(c,"SELECT table_id FROM takeaway_points WHERE table_id=?",(t["id"],)))
            if takeaway and party!=1:
                raise RuleError("Takeaway orders use one collection token per checkout.")
            def existing():
                prev=self.one(c,"SELECT * FROM orders WHERE id=?",(request_id,))
                if prev:
                    saved=self.rows(c,"SELECT item_id,qty FROM order_items WHERE order_id=?",(request_id,))
                    saved_notes=self.rows(c,"SELECT item_id,portion,instruction FROM order_item_instructions WHERE order_id=? ORDER BY item_id,portion",(request_id,))
                    if [(i["item_id"],i["portion"],i["instruction"]) for i in saved_notes]!=notes:
                        raise RuleError("This checkout belongs to a different order.")
                    if (prev["restaurant_id"],prev["table_id"],prev["visit_id"],prev["party_size"]) != (r,t["id"],visit_id,party) or {i["item_id"]:i["qty"] for i in saved} != cart:
                        raise RuleError("This checkout belongs to a different order.")
                return prev

            prev=existing()
            if prev: return prev
            items=[]
            for item_id,qty in sorted(cart.items()):
                m=self.one(c,"SELECT * FROM menu WHERE restaurant_id=? AND id=? AND active=1 AND stock>=? AND NOT EXISTS (SELECT 1 FROM menu_categories mc WHERE mc.restaurant_id=menu.restaurant_id AND mc.name=menu.category AND mc.active=0)",(r,item_id,qty))
                if not m:
                    prev=existing()
                    if prev: return prev
                    raise RuleError("An item is no longer available in that quantity. Update your cart.")
                items.append((item_id,m["name"],qty,m["price_paise"]))
            total=sum(i[2]*i[3] for i in items)
            k=token()
            inserted=self.q(c,"INSERT INTO orders(id,restaurant_id,table_id,tracking_token,visit_id,party_size,created_at,payment_status,status,total_paise) VALUES (?,?,?,?,?,?,?,'PENDING','AWAITING_PAYMENT',?) ON CONFLICT(id) DO NOTHING",
                (request_id,r,t["id"],k,visit_id,party,now(),total)).rowcount
            if not inserted: return existing()
            for i in items:
                self.q(c,"INSERT INTO order_items VALUES (?,?,?,?,?)",(request_id,*i))
            for note in notes:
                self.q(c,"INSERT INTO order_item_instructions VALUES (?,?,?,?)",(request_id,*note))
            if takeaway:
                # Random human-readable codes are enforced unique by the database.
                for _ in range(10):
                    if self.q(c,"INSERT INTO takeaway_order_tokens VALUES (?,?) ON CONFLICT(collection_token) DO NOTHING",(request_id,"TA-"+secrets.token_hex(4).upper())).rowcount:
                        break
                else:
                    raise RuleError("Could not reserve a collection token. Please retry checkout.")
            return self.one(c,"SELECT * FROM orders WHERE id=?",(request_id,))

    def _order_items(self,c,oid):
        return self._order_items_many(c,[oid])[oid]

    def _order_items_many(self,c,order_ids):
        """Load item details and portion notes in bounded batches.

        Call only with IDs already authorized by the enclosing read/transaction.
        Avoid two database round trips per ticket on kitchen and owner screens.
        """
        ids=list(dict.fromkeys(order_ids))
        result={oid:[] for oid in ids}
        for start in range(0,len(ids),100):
            batch=ids[start:start+100]
            placeholders=",".join("?" for _ in batch)
            items=self.rows(c,"SELECT * FROM order_items WHERE order_id IN ("+placeholders+") ORDER BY order_id,item_id",batch)
            notes=self.rows(c,"SELECT order_id,item_id,portion,instruction FROM order_item_instructions WHERE order_id IN ("+placeholders+") ORDER BY order_id,item_id,portion",batch)
            by_item={}
            for note in notes:
                by_item.setdefault((note["order_id"],note["item_id"]),{})[note["portion"]]=note["instruction"]
            for item in items:
                instructions=by_item.get((item["order_id"],item["item_id"]),{})
                item["instructions"]=[instructions.get(n,"") for n in range(1,item["qty"]+1)]
                result[item["order_id"]].append(item)
        return result

    def _order_label(self,o):
        o["order_type"]="TAKEAWAY" if o.get("collection_token") else "DINE_IN"
        if o["order_type"]=="TAKEAWAY":
            o["label"]="Takeaway · "+o["collection_token"]
        return o

    def order(self,k):
        with self.tx() as c:
            o=self.one(c,"SELECT o.*,t.label,t.token AS table_token, p.collection_token,l.group_id FROM orders o JOIN dining_tables t ON o.table_id=t.id LEFT JOIN takeaway_order_tokens p ON p.order_id=o.id LEFT JOIN dining_group_orders l ON l.order_id=o.id WHERE o.tracking_token=?",(k,))
            if o:
                o["checkout_closed"]=bool(self.one(c,"SELECT order_id FROM closed_checkouts WHERE order_id=?",(o["id"],)))
                if self.one(c,"SELECT order_id FROM cancelled_group_orders WHERE order_id=?",(o["id"],)):
                    o["status"]="CANCELLED"
                self._order_label(o)
                o["items"]=self._order_items(c,o["id"])
                o["events"]=self.rows(c,"SELECT * FROM order_events WHERE order_id=? ORDER BY occurred_at,id",(o["id"],))
            return o
    def abandon_checkout(self,k):
        """Close an unpaid checkout before allowing changes to its cart."""
        with self.tx(True) as c:
            lock=" FOR UPDATE" if self.url else ""
            o=self.one(c,"SELECT * FROM orders WHERE tracking_token=?"+lock,(k,))
            if not o or o["payment_status"]=="PAID" or self.one(c,"SELECT order_id FROM dining_group_orders WHERE order_id=?",(o["id"],)):
                raise RuleError("This order can no longer be edited.")
            self.q(c,"INSERT INTO closed_checkouts VALUES (?) ON CONFLICT(order_id) DO NOTHING",(o["id"],))

    def simulate_payment(self,k,success):
        """TEST ONLY. Never treats a client flag as evidence of a real payment."""
        with self.tx(True) as c:
            lock=" FOR UPDATE" if self.url else ""
            o=self.one(c,"SELECT * FROM orders WHERE tracking_token=?"+lock,(k,))
            if not o: raise RuleError("Invalid order.")
            if self.one(c,"SELECT order_id FROM dining_group_orders WHERE order_id=?",(o["id"],)): raise RuleError("Use the dining group bill.")
            if o["payment_status"]=="PAID": return
            if self.one(c,"SELECT order_id FROM closed_checkouts WHERE order_id=?",(o["id"],)):
                raise RuleError("This checkout was closed. Return to the table menu.")
            if not success:
                self.q(c,"UPDATE orders SET payment_status='FAILED' WHERE id=?",(o["id"],))
                return
            items=self.rows(c,"SELECT * FROM order_items WHERE order_id=? ORDER BY item_id",(o["id"],))
            for i in items:
                n=self.q(c,"UPDATE menu SET stock=stock-? WHERE id=? AND restaurant_id=? AND active=1 AND stock>=? AND NOT EXISTS (SELECT 1 FROM menu_categories mc WHERE mc.restaurant_id=menu.restaurant_id AND mc.name=menu.category AND mc.active=0)",
                    (i["qty"],i["item_id"],o["restaurant_id"],i["qty"])).rowcount
                if n!=1: raise RuleError("Stock changed. No simulated payment was recorded; please start a fresh order.")
            ts,day=now(),today()
            self.q(c,"UPDATE orders SET payment_status='PAID',payment_ref=?,paid_at=?,business_date=?,status='NEW' WHERE id=?",
                ("sim_"+ident(),ts,day,o["id"]))
            self.q(c,"INSERT INTO order_events VALUES (?,?,?,?)",(ident(),o["id"],"NEW",ts))
            self._after_simulated_payment(c,o,ts,day)
    def _after_simulated_payment(self,c,o,ts,day):
        """Optional transaction hook for a payment ledger."""
    def paid_orders(self,r,day=None,active=False):
        with self.tx() as c:
            return self._paid_orders(c,r,day,active)

    def _paid_orders(self,c,r,day=None,active=False):
        sql="SELECT o.*,t.label, p.collection_token FROM orders o JOIN dining_tables t ON t.id=o.table_id LEFT JOIN takeaway_order_tokens p ON p.order_id=o.id WHERE o.restaurant_id=? AND o.payment_status='PAID'"
        params=[r]
        if day: sql+=" AND business_date=?";params.append(day)
        if active: sql+=" AND status<>'SERVED'"
        orders=self.rows(c,sql+" ORDER BY created_at DESC",params)
        item_details=self._order_items_many(c,[o["id"] for o in orders])
        for o in orders:
            self._order_label(o)
            o["items"]=item_details[o["id"]]
        return orders
    def advance(self,r,oid,expected):
        if expected not in STAGES[:-1]: raise RuleError("Order cannot advance.")
        dest=STAGES[STAGES.index(expected)+1]
        with self.tx(True) as c:
            n=self.q(c,"UPDATE orders SET status=? WHERE restaurant_id=? AND id=? AND status=? AND payment_status='PAID'",(dest,r,oid,expected)).rowcount
            if n!=1: raise RuleError("Order was already updated or is unavailable.")
            self.q(c,"INSERT INTO order_events VALUES (?,?,?,?)",(ident(),oid,dest,now()))
    def table_totals(self,r,day):
        result={}
        for o in self.paid_orders(r,day):
            entry=result.setdefault(o["table_id"],{"table":"Takeaway" if o["order_type"]=="TAKEAWAY" else o["label"],"order_type":o["order_type"],"orders":0,"total_paise":0,"items":0})
            entry["orders"]+=1
            entry["total_paise"]+=o["total_paise"]
            entry["items"]+=sum(i["qty"] for i in o["items"])
        return sorted(result.values(),key=lambda x:x["table"])
    def revenue_trend(self,r,day,days=7):
        end=date.fromisoformat(day)
        start=end-timedelta(days=days-1)
        with self.tx() as c:
            rows=self.rows(c,"SELECT business_date,SUM(total_paise) AS revenue FROM orders WHERE restaurant_id=? AND payment_status='PAID' AND business_date BETWEEN ? AND ? GROUP BY business_date",(r,start.isoformat(),day))
        values={x["business_date"]:x["revenue"] for x in rows}
        return [{"Date":(start+timedelta(days=i)).isoformat(),"Test revenue (INR)":values.get((start+timedelta(days=i)).isoformat(),0)/100} for i in range(days)]
    def stats(self,r,day):
        return self._stats_from_orders(self.paid_orders(r,day))

    def _stats_from_orders(self,orders):
        visits, dishes={},{}
        for o in orders:
            visits[o["visit_id"]]=max(o["party_size"],visits.get(o["visit_id"],0))
            for i in o["items"]:
                name=i["name"]
                dishes[name]=dishes.get(name,0)+i["qty"]
        channels={kind:{"orders":0,"revenue":0} for kind in ("DINE_IN","TAKEAWAY")}
        for o in orders:
            channels[o["order_type"]]["orders"]+=1
            channels[o["order_type"]]["revenue"]+=o["total_paise"]
        return {"channels":channels,"orders":len(orders),"customers":sum(visits.values()),"visits":len(visits),
                "revenue":sum(o["total_paise"] for o in orders),
                "items":sum(dishes.values()),"dishes":dishes,"records":orders}



_SCHEMA_STEPS = {
    "open_transaction", "postgres_driver", "postgres_connect", "sqlite_connect",
    "set_search_path", "create_schema", "read_schema_file",
    "execute_schema_statement", "insert_restaurant", "seed_tables", "seed_menu",
    "transaction_commit",
}

def schema_startup_detail(exc):
    """Return only fixed startup markers and a statement ordinal, never SQL or data."""
    operation, statement_number = "unknown", 0
    tb = exc.__traceback__
    init_code = Store.init.__code__
    tx_code = Store.tx.__wrapped__.__code__
    while tb is not None:
        frame = tb.tb_frame
        if frame.f_code is init_code or frame.f_code is tx_code:
            step = frame.f_locals.get("db_startup_step")
            if type(step) is str and step in _SCHEMA_STEPS:
                operation = step
                statement_number = 0
                if step == "execute_schema_statement":
                    ordinal = frame.f_locals.get("schema_statement")
                    if type(ordinal) is int and 1 <= ordinal <= 10000:
                        statement_number = ordinal
        tb = tb.tb_next
    return operation, str(statement_number) if statement_number else "none"
