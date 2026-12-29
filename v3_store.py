"""V3 restaurant-scoped staff access, audit, catalog and test-payment ledger.

StaffView is the authenticated application service boundary; guest flows use
DiningStore's token-scoped methods. Never pass the raw store to staff pages.
"""
import hashlib
import hmac
import inspect
import json
import re
import secrets
import time
import random
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from dining import DiningStore
from store import RuleError, ident, now, today

PERMISSIONS = {
    "overview": "Revenue dashboard", "menu": "Menu editing and pricing", "stock": "Stock quantity only",
    "tables": "Tables and QR", "branding": "Restaurant branding",
    "kitchen": "Kitchen orders", "billing": "Billing and collections",
    "service": "Customer service bell", "audit": "Audit log", "ai": "AI Business Assistant",
}
DEFAULT_ROLES = {
    "Owner": tuple(PERMISSIONS) + ("users",),
    "Manager": ("overview", "menu", "tables", "kitchen", "billing", "service"),
    "Kitchen": ("kitchen", "service"),
    "Cashier": ("billing", "service"),
    "Waiter": ("service",),
    "Stock Manager": ("stock",),
    "Accountant": ("overview",),
}
PAGES = {
    "Overview": "overview", "Menu & stock": "menu", "Tables & QR": "tables",
    "Branding": "branding", "Kitchen": "kitchen", "Billing": "billing",
    "Service bell": "service", "User & roles": "users", "Audit log": "audit", "AI Copilot": "ai",
}
def workspace_permissions(page):
    return ("menu","stock") if page=="Menu & stock" else (PAGES[page],)

PAYMENT_METHODS = {
    "CASH": "Cash", "GPAY": "GPay", "PHONEPE": "PhonePe",
    "PAYTM": "Paytm", "OTHER_UPI": "Other UPI", "CARD": "Card",
    "OTHER_ONLINE": "Other online", "OTHER": "Other payment",
    "ONLINE_TEST": "Online test / unspecified", "UNKNOWN": "Legacy unknown",
}
ONLINE_METHODS = {"GPAY", "PHONEPE", "PAYTM", "OTHER_UPI", "CARD", "OTHER_ONLINE", "ONLINE_TEST"}
MANUAL_METHODS = tuple(k for k in PAYMENT_METHODS if k not in {"ONLINE_TEST", "UNKNOWN"})
DIETS = {"UNSPECIFIED": "Not specified", "VEG": "Vegetarian", "NON_VEG": "Non-vegetarian", "VEGAN": "Vegan"}
_USER = re.compile(r"[a-z0-9][a-z0-9_.-]{2,63}")
_active_call = ContextVar("v3_staff_call", default=None)

# PostgreSQL asks the client to rerun these: serialization failure and deadlock.
RETRY_SQLSTATES = ("40001", "40P01")
MAX_ATTEMPTS = 4
# Actions that change one record. The named argument identifies it, so the audit
# snapshot reads only that record, not the restaurant's whole history.
AUDIT_TARGETS = {
    "advance": "oid", "acknowledge_allergy": "oid", "cancel_order_by_staff": "oid",
    "confirm_takeaway_payment": "oid", "advance_service": "request_id",
    "confirm_cash": "gid", "confirm_payment": "gid", "close_group": "gid",
    "set_stock": "item_id", "save_item": "item_id",
}
LOGIN_WINDOW = 300
LOGIN_MAX_FAILURES = 5           # per username from one client address
LOGIN_GLOBAL_MAX_FAILURES = 50   # per username from all addresses together

def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()
    return f"{salt}:{digest}"

def password_matches(password, saved):
    return hmac.compare_digest(password_hash(password, saved.split(":")[0]), saved)

def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()

def validate_parts(parts, total):
    if not isinstance(parts, (list, tuple)) or not 1 <= len(parts) <= len(MANUAL_METHODS):
        raise RuleError("Enter one or more payment amounts.")
    methods = set()
    for method, amount in parts:
        if method not in MANUAL_METHODS or method in methods or type(amount) is not int or amount < 0 or (amount == 0 and total != 0):
            raise RuleError("Use distinct payment methods and positive amounts.")
        methods.add(method)
    if sum(a for _, a in parts) != total:
        raise RuleError("Payment amounts must equal the final bill exactly.")

# Staff operations have independent permission checks; changing a widget cannot
# grant permission. Every operation accepts a restaurant ID as its first arg.
READ_PERMS = {
    "stats": ("overview", "billing"), "revenue_trend": ("overview",),
    "menu": ("menu", "stock", "overview"), "branding": tuple(PERMISSIONS) + ("users",),
    "tables": ("tables",), "kitchen_orders": ("kitchen",),
    "kitchen_group_totals": ("kitchen",), "staff_groups": ("billing",),
    "table_totals": ("billing",), "paid_orders": ("billing",),
    "service_queue": ("service",), "categories": ("menu",),
    "staff_roles": ("users",), "staff_users": ("users",),
    "audit_entries": ("audit",), "audit_filters": ("audit",), "menu_photos": ("menu",), "payment_summary": ("overview", "billing"),
    "collection_breakdown": ("billing",), "pending_takeaways": ("billing",),
}
WRITE_PERMS = {
    "save_item": "menu", "set_stock": ("menu","stock"), "save_category": "menu",
    "add_table": "tables", "takeaway_point": "tables", "set_capacity": "tables",
    "save_branding": "branding", "advance": "kitchen", "acknowledge_allergy": "kitchen",
    "advance_service": "service", "confirm_cash": "billing", "confirm_payment": "billing",
    "close_group": "billing", "confirm_takeaway_payment": "billing",
    "cancel_order_by_staff": ("billing","kitchen"), "save_role": "users", "save_user": "users",
}

class StaffView:
    def __init__(self, store, rid, session):
        self._store, self._rid, self._session = store, rid, session

    def __getattr__(self, action):
        if action not in READ_PERMS and action not in WRITE_PERMS and action != "seats":
            raise AttributeError(action)
        def invoke(*args, **kwargs):
            if action == "seats":
                # Existing seat settings takes a table ID; explicitly scope it.
                self._store.authorize(self._rid, self._session, ("tables",))
                with self._store.tx() as c:
                    if not self._store.one(c, "SELECT id FROM dining_tables WHERE id=? AND restaurant_id=?", (args[0], self._rid)):
                        raise RuleError("Table unavailable.")
                return self._store.seats(*args, **kwargs)
            if not args or args[0] != self._rid:
                raise RuleError("Restaurant access denied.")
            perm = WRITE_PERMS[action] if action in WRITE_PERMS else READ_PERMS[action]
            if isinstance(perm,str): perm=(perm,)
            self._store.authorize(self._rid, self._session, perm)
            if action not in WRITE_PERMS:
                return getattr(self._store, action)(*args, **kwargs)
            method = getattr(self._store, action)
            target = None
            if action in AUDIT_TARGETS:
                bound=inspect.signature(method).bind(*args, **kwargs)
                bound.apply_defaults()
                target=bound.arguments[AUDIT_TARGETS[action]]
            ctx = _active_call.set((self._rid, self._session, perm, action, target))
            try:
                return self._store.run_with_retry(method, *args, **kwargs)
            finally:
                _active_call.reset(ctx)
        return invoke

class V3Store(DiningStore):
    def run_with_retry(self, operation, *args, **kwargs):
        """Rerun a whole, rolled-back transaction after a PostgreSQL conflict."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return operation(*args, **kwargs)
            except Exception as exc:
                if getattr(exc, "sqlstate", None) not in RETRY_SQLSTATES:
                    raise
                if attempt == MAX_ATTEMPTS:
                    raise RuleError("The system is busy. Refresh and try again.") from None
                time.sleep(0.05 * 2 ** (attempt - 1) + random.random() * 0.05)

    @contextmanager
    def tx(self, write=False):
        with super().tx(write) as c:
            call = _active_call.get() if write else None
            if call:
                rid, session, perms, action, target = call
                if self.url:
                    self.q(c,"SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
                actor = self._authorize(c, rid, session, perms, lock=True)
                before = self._snapshot(c, rid, action, target)
            yield c
            if call:
                after = self._snapshot(c, rid, action, target)
                if before != after:
                    old = {k:v for k,v in before.items() if after.get(k) != v}
                    new = {k:v for k,v in after.items() if before.get(k) != v}
                    ids = ",".join(sorted(set(old)|set(new)))
                    self._audit(c, rid, actor, action, ids, old, new)

    def init_v3(self, r, name, seed, owner_password, demo_passwords=None):
        super().init(r, name, seed)
        with self.tx(True) as c:
            # Migrate existing free-text categories without losing items or IDs.
            self.one(c,"SELECT id FROM restaurants WHERE id=?"+(" FOR UPDATE" if self.url else ""),(r,))
            self.q(c, "INSERT INTO menu_categories(restaurant_id,name,sort_order,active) SELECT DISTINCT restaurant_id,category,0,1 FROM menu WHERE restaurant_id=? ON CONFLICT(restaurant_id,name) DO NOTHING", (r,))
            for role, permissions in DEFAULT_ROLES.items():
                self.q(c, "INSERT INTO staff_roles VALUES (?,?,?) ON CONFLICT(restaurant_id,name) DO NOTHING", (r,role,json.dumps(permissions)))
            if not self.one(c, "SELECT id FROM staff_users WHERE restaurant_id=? LIMIT 1", (r,)):
                if not owner_password: raise RuleError("Configure the initial owner password.")
                self.q(c, "INSERT INTO staff_users VALUES (?,?,?,?,?,?,1)", (ident(),r,"owner","Restaurant Owner","Owner",password_hash(owner_password)))
                for username, role, password in demo_passwords or []:
                    self.q(c, "INSERT INTO staff_users VALUES (?,?,?,?,?,?,1)", (ident(),r,username,role,role,password_hash(password)))
            self._protect_audit(c)

    def _protect_audit(self,c):
        # DB-owner maintenance can still alter triggers; application users cannot.
        if self.url:
            self.q(c, """CREATE OR REPLACE FUNCTION reject_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Audit records are append-only'; END; $$""")
            self.q(c, "DROP TRIGGER IF EXISTS audit_no_change ON audit_log")
            self.q(c, "CREATE TRIGGER audit_no_change BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_mutation()")
        else:
            for op in ("UPDATE", "DELETE"):
                self.q(c, f"CREATE TRIGGER IF NOT EXISTS audit_no_{op.lower()} BEFORE {op} ON audit_log BEGIN SELECT RAISE(ABORT, 'Audit records are append-only'); END")

    def _audit(self,c,r,actor,action,entity="",old=None,new=None):
        self.q(c, "INSERT INTO audit_log VALUES (?,?,?,?,?,?,?,?,?,?)",
               (ident(),r,actor.get("id"),actor.get("display_name","Unknown"),actor.get("role_name","Guest"),action,entity,now(),json.dumps(old or {},ensure_ascii=False),json.dumps(new or {},ensure_ascii=False)))

    def _snapshot(self,c,r,action,target=None):
        # Explicit columns omit passwords, tokens, private allergy text, and photos.
        if action in ("save_user", "save_role"):
            queries = (
                ("users", "SELECT id,username,display_name,role_name,active FROM staff_users WHERE restaurant_id=?"),
                ("roles", "SELECT name AS id,permissions FROM staff_roles WHERE restaurant_id=?"),
            )
        elif action in ("save_item","set_stock") and target is not None:
            rows=self.rows(c,"SELECT m.id,m.name,m.category,m.description,m.price_paise,m.stock,m.active,d.diet,d.featured FROM menu m LEFT JOIN menu_item_metadata d ON m.id=d.item_id WHERE m.restaurant_id=? AND m.id=?",(r,target))
            result={"menu:"+row["id"]:row for row in rows}
            if action=="save_item" and rows:
                photo=self.one(c,"SELECT p.image_b64 FROM menu_photos p JOIN menu m ON m.id=p.item_id WHERE m.restaurant_id=? AND m.id=?",(r,target))
                if photo: result["photo:"+target]={"sha256":token_hash(photo["image_b64"])}
                pairs=self.rows(c,"SELECT p.recommended_id FROM menu_item_pairs p JOIN menu m ON m.id=p.item_id WHERE m.restaurant_id=? AND m.id=? ORDER BY p.recommended_id",(r,target))
                if pairs: result["recommendations:"+target]={"items":[p["recommended_id"] for p in pairs]}
            return result
        elif action in ("save_category","save_item","set_stock"):
            queries = (
                ("menu", "SELECT m.id,m.name,m.category,m.description,m.price_paise,m.stock,m.active,d.diet,d.featured FROM menu m LEFT JOIN menu_item_metadata d ON m.id=d.item_id WHERE m.restaurant_id=?"),
                ("categories","SELECT name AS id,sort_order,active FROM menu_categories WHERE restaurant_id=?"),
            )
        elif action in ("add_table","takeaway_point","set_capacity"):
            queries=(("tables","SELECT t.id,t.label,s.capacity,CASE WHEN p.table_id IS NULL THEN 0 ELSE 1 END AS takeaway FROM dining_tables t LEFT JOIN table_seat_capacity s ON s.table_id=t.id LEFT JOIN takeaway_points p ON p.table_id=t.id WHERE t.restaurant_id=?"),)
        elif action=="save_branding":
            queries=(("branding","SELECT r.id,r.name,b.tagline FROM restaurants r LEFT JOIN restaurant_branding b ON r.id=b.restaurant_id WHERE r.id=?"),)
        elif action in AUDIT_TARGETS:
            return self._target_snapshot(c,r,action,target)
        else: queries=()
        result={f"{kind}:{row['id']}":row for kind,sql in queries for row in self.rows(c,sql,(r,))}
        if action=="save_item":
            photos=self.rows(c,"SELECT m.id,p.image_b64 FROM menu m JOIN menu_photos p ON p.item_id=m.id WHERE m.restaurant_id=?",(r,))
            for row in photos: result["photo:"+row["id"]]={"sha256":token_hash(row["image_b64"])}
            pairs=self.rows(c,"SELECT p.item_id,p.recommended_id FROM menu_item_pairs p JOIN menu m ON m.id=p.item_id WHERE m.restaurant_id=? ORDER BY p.recommended_id",(r,))
            for pair in pairs: result.setdefault("recommendations:"+pair["item_id"],{"items":[]})["items"].append(pair["recommended_id"])
        if action=="save_branding":
            photo=self.one(c,"SELECT logo_b64 FROM restaurant_branding WHERE restaurant_id=?",(r,))
            if photo: result["logo:"+r]={"sha256":token_hash(photo["logo_b64"])}
        return result

    def _target_snapshot(self,c,r,action,target):
        order="SELECT o.id,o.status,o.payment_status,o.total_paise,o.paid_at,a.acknowledged_at FROM orders o LEFT JOIN order_allergies a ON a.order_id=o.id WHERE o.restaurant_id=? AND "
        payment="SELECT id,bill_id,method,amount_paise,source FROM payment_entries WHERE restaurant_id=? AND bill_type=? AND bill_id=?"
        if action=="advance_service":
            queries=(("service","SELECT s.id,s.status,s.acknowledged_at,s.resolved_at FROM service_requests s JOIN dining_tables t ON t.id=s.table_id WHERE t.restaurant_id=? AND s.id=?",(r,target)),)
        elif action in ("confirm_cash","confirm_payment","close_group"):
            queries=(
                ("groups","SELECT id,status,payment_method,paid_at FROM dining_groups WHERE restaurant_id=? AND id=?",(r,target)),
                ("orders",order+"o.visit_id=?",(r,target)),
                ("payments",payment,(r,"GROUP",target)),
            )
        else:
            queries=(("orders",order+"o.id=?",(r,target)),)
            if action=="confirm_takeaway_payment":
                queries+=(("payments",payment,(r,"ORDER",target)),)
        return {f"{kind}:{row['id']}":row for kind,sql,args in queries for row in self.rows(c,sql,args)}

    def cancel_order_by_staff(self,r,oid,reason,restock=False):
        """Cancel an unpaid dine-in ticket; keep it and its items on record."""
        reason=reason.strip() if isinstance(reason,str) else ""
        if not 3<=len(reason)<=200: raise RuleError("Enter a cancellation reason (3 to 200 characters).")
        call=_active_call.get()
        if not call: raise RuleError("Sign in again.")
        with self.tx(True) as c:
            lock=" FOR UPDATE" if self.url else ""
            link=self.one(c,"SELECT l.group_id FROM dining_group_orders l JOIN orders o ON o.id=l.order_id WHERE o.restaurant_id=? AND o.id=?",(r,oid))
            if not link: raise RuleError("Only an active dine-in order can be cancelled.")
            g=self.one(c,"SELECT * FROM dining_groups WHERE id=? AND restaurant_id=?"+lock,(link["group_id"],r))
            o=self.one(c,"SELECT * FROM orders WHERE id=? AND restaurant_id=?"+lock,(oid,r))
            if not g or g["status"] not in ("OPEN","BILL_REQUESTED") or o["payment_status"]!="PENDING":
                raise RuleError("Paid or closed orders cannot be cancelled.")
            self._ticket_numbers(c,g["id"],persist=True)
            self._cancel_ticket_rows(c,g,oid,bool(restock))
            if g["status"]=="BILL_REQUESTED":
                # The amount changed, so the bill must be requested again.
                self.q(c,"UPDATE dining_groups SET status='OPEN',payment_method=NULL WHERE id=?",(g["id"],))
                self.q(c,"DELETE FROM dining_bill_requests WHERE group_id=?",(g["id"],))
            rid,session,perms,_,_=call
            self._audit(c,r,self._authorize(c,rid,session,perms),"cancel_reason",oid,
                        new={"reason":reason,"stock_returned":bool(restock),"kitchen_status":o["status"]})

    def _authorize(self,c,r,session,perms=(),lock=False):
        if not session: raise RuleError("Sign in again.")
        suffix = " FOR UPDATE OF u" if lock and self.url else ""
        actor=self.one(c,"SELECT u.id,u.username,u.display_name,u.role_name,p.permissions FROM staff_sessions s JOIN staff_users u ON u.id=s.user_id JOIN staff_roles p ON p.restaurant_id=u.restaurant_id AND p.name=u.role_name WHERE s.token_hash=? AND s.expires_at>? AND u.restaurant_id=? AND u.active=1"+suffix,(token_hash(session),int(time.time()),r))
        if not actor: raise RuleError("Session expired or account inactive. Sign in again.")
        actor["permissions"]=json.loads(actor["permissions"])
        if perms and not set(perms).intersection(actor["permissions"]): raise RuleError("You do not have permission for this action.")
        return actor

    def authorize(self,r,session,perms=()):
        with self.tx() as c: return self._authorize(c,r,session,perms)

    def login(self,r,username,password,source="unknown",recovery_code="",owner_recovery_code=""):
        """Throttle per username and client address, with a wider backstop.

        An active Owner who also supplies the deployment's recovery code skips
        the throttle, so other people's wrong guesses cannot lock the Owner out.
        """
        username=username.strip().lower()
        if not _USER.fullmatch(username) or not isinstance(password,str) or len(password)>1024: return None
        recovery=bool(owner_recovery_code and len(owner_recovery_code)>=32 and recovery_code
                      and hmac.compare_digest(recovery_code.encode(),owner_recovery_code.encode()))
        success=None
        with self.tx(True) as c:
            # Serialize login attempts and bootstrap operations per restaurant.
            self.one(c,"SELECT id FROM restaurants WHERE id=?"+(" FOR UPDATE" if self.url else ""),(r,))
            current=int(time.time())
            keys=((token_hash(username+"|"+str(source)),LOGIN_MAX_FAILURES),
                  (token_hash(username),LOGIN_GLOBAL_MAX_FAILURES))
            limits=[]
            for key,maximum in keys:
                row=self.one(c,"SELECT * FROM staff_login_limits WHERE restaurant_id=? AND username=?",(r,key))
                fresh=bool(row and current-row["window_start"]<LOGIN_WINDOW)
                limits.append((key,maximum,row["window_start"] if fresh else current,row["failures"] if fresh else 0))
            u=self.one(c,"SELECT * FROM staff_users WHERE restaurant_id=? AND username=?",(r,username))
            owner_recovery=bool(recovery and u and u["role_name"]=="Owner")
            if not owner_recovery and any(failures>=maximum for _,maximum,_,failures in limits): return None
            valid=password_matches(password,u["password_hash"]) if u else password_matches(password,"0"*32+":"+"0"*64)
            if u and valid and u["active"]:
                success=secrets.token_urlsafe(32)
                self.q(c,"DELETE FROM staff_sessions WHERE expires_at<=?",(current,))
                self.q(c,"INSERT INTO staff_sessions VALUES (?,?,?)",(token_hash(success),u["id"],current+43200))
                for key,_ in keys:
                    self.q(c,"DELETE FROM staff_login_limits WHERE restaurant_id=? AND username=?",(r,key))
                self._audit(c,r,u,"recovery_sign_in" if owner_recovery else "sign_in",u["id"])
            else:
                for key,_,start,failures in limits:
                    self.q(c,"INSERT INTO staff_login_limits VALUES (?,?,?,?) ON CONFLICT(restaurant_id,username) DO UPDATE SET window_start=excluded.window_start,failures=excluded.failures",(r,key,start,failures+1))
                # Do not expose whether a username exists or log attempted secret.
                self._audit(c,r,{"display_name":username,"role_name":"Unauthenticated"},"failed_sign_in")
        return success

    def logout(self,r,session):
        with self.tx(True) as c:
            try: actor=self._authorize(c,r,session)
            except RuleError: return
            self.q(c,"DELETE FROM staff_sessions WHERE token_hash=?",(token_hash(session),))
            self._audit(c,r,actor,"sign_out",actor["id"])

    def record_workspace(self,r,session,page):
        if page not in PAGES: return
        with self.tx(True) as c:
            actor=self._authorize(c,r,session,workspace_permissions(page))
            self._audit(c,r,actor,"view_workspace",page)

    def staff(self,r,session):
        return StaffView(self,r,session)

    def staff_roles(self,r):
        with self.tx() as c:
            return self.rows(c,"SELECT * FROM staff_roles WHERE restaurant_id=? ORDER BY name",(r,))

    def staff_users(self,r):
        with self.tx() as c:
            return self.rows(c,"SELECT id,username,display_name,role_name,active FROM staff_users WHERE restaurant_id=? ORDER BY username",(r,))

    def save_role(self,r,name,permissions):
        name=name.strip()
        if not name or len(name)>60 or name.casefold() in ("owner","new role") or not set(permissions)<=set(PERMISSIONS) or not permissions:
            raise RuleError("Choose a non-owner role name and at least one valid workspace.")
        with self.tx(True) as c:
            self.q(c,"INSERT INTO staff_roles VALUES (?,?,?) ON CONFLICT(restaurant_id,name) DO UPDATE SET permissions=excluded.permissions",(r,name,json.dumps(sorted(set(permissions)))))

    def save_user(self,r,username,display_name,role,active=True,password=None,user_id=None):
        username,display_name=username.strip().lower(),display_name.strip()
        if not _USER.fullmatch(username) or not display_name or len(display_name)>100:
            raise RuleError("Enter a username (3–64 letters, numbers, dot, dash or underscore) and display name.")
        if password and not 12<=len(password)<=1024: raise RuleError("Use a password of at least 12 characters.")
        if not user_id and not password: raise RuleError("Set an initial password.")
        with self.tx(True) as c:
            self.one(c,"SELECT id FROM restaurants WHERE id=?"+(" FOR UPDATE" if self.url else ""),(r,))
            if not self.one(c,"SELECT name FROM staff_roles WHERE restaurant_id=? AND name=?",(r,role)): raise RuleError("Role unavailable.")
            existing=self.one(c,"SELECT * FROM staff_users WHERE restaurant_id=? AND id=?",(r,user_id)) if user_id else None
            if user_id and not existing: raise RuleError("User unavailable.")
            duplicate=self.one(c,"SELECT id FROM staff_users WHERE restaurant_id=? AND username=?",(r,username))
            if duplicate and duplicate["id"]!=user_id: raise RuleError("Username already exists.")
            if existing:
                call=_active_call.get()
                actor=self._authorize(c,r,call[1],("users",)) if call else None
                if existing["role_name"]=="Owner" and existing["active"] and (role!="Owner" or not active):
                    if not self.one(c,"SELECT id FROM staff_users WHERE restaurant_id=? AND role_name='Owner' AND active=1 AND id<>?",(r,user_id)):
                        raise RuleError("Keep at least one active Owner.")
                self.q(c,"UPDATE staff_users SET username=?,display_name=?,role_name=?,active=?,password_hash=? WHERE restaurant_id=? AND id=?",(username,display_name,role,int(active),password_hash(password) if password else existing["password_hash"],r,user_id))
                if password or not active or role!=existing["role_name"]:
                    self.q(c,"DELETE FROM staff_sessions WHERE user_id=?",(user_id,))
                if password and actor:
                    self._audit(c,r,actor,"reset_password",user_id)
            else:
                user_id=ident()
                self.q(c,"INSERT INTO staff_users VALUES (?,?,?,?,?,?,?)",(user_id,r,username,display_name,role,password_hash(password),int(active)))
            return user_id

    def audit_entries(self,r,limit=500,offset=0,actor=None,action=None):
        sql="SELECT * FROM audit_log WHERE restaurant_id=?"
        params=[r]
        if actor is not None:
            sql+=" AND actor_name=?";params.append(actor)
        if action is not None:
            sql+=" AND action=?";params.append(action)
        params.extend((min(2000,max(1,int(limit))),max(0,int(offset))))
        with self.tx() as c:
            return self.rows(c,sql+" ORDER BY occurred_at DESC,id DESC LIMIT ? OFFSET ?",params)

    def audit_filters(self,r):
        with self.tx() as c:
            actors=self.rows(c,"SELECT DISTINCT actor_name FROM audit_log WHERE restaurant_id=? ORDER BY actor_name",(r,))
            actions=self.rows(c,"SELECT DISTINCT action FROM audit_log WHERE restaurant_id=? ORDER BY action",(r,))
        return [a["actor_name"] for a in actors],[a["action"] for a in actions]

    def menu_photos(self,r,item_ids):
        """Fetch uploaded images only for a small page of restaurant dishes."""
        ids=list(dict.fromkeys(item_ids))
        if not ids: return {}
        if len(ids)>24: raise RuleError("Choose up to 24 dishes at a time.")
        placeholders=",".join("?" for _ in ids)
        with self.tx() as c:
            rows=self.rows(c,"SELECT m.id,p.image_b64 FROM menu m JOIN menu_photos p ON p.item_id=m.id WHERE m.restaurant_id=? AND m.id IN ("+placeholders+")",[r,*ids])
        return {row["id"]:row["image_b64"] for row in rows}

    def categories(self,r):
        with self.tx() as c: return self.rows(c,"SELECT * FROM menu_categories WHERE restaurant_id=? ORDER BY sort_order,name",(r,))

    def save_category(self,r,name,sort_order,active=True,previous=None):
        name=name.strip()
        if not name or len(name)>80 or type(sort_order)!=int or not 0<=sort_order<=10000 or name.casefold() in ("all","all categories","new"):
            raise RuleError("Choose a category name (not All) and sort order from 0 to 10000.")
        with self.tx(True) as c:
            self.one(c,"SELECT id FROM restaurants WHERE id=?"+(" FOR UPDATE" if self.url else ""),(r,))
            if previous and not self.one(c,"SELECT name FROM menu_categories WHERE restaurant_id=? AND name=?",(r,previous)): raise RuleError("Category unavailable.")
            duplicate=self.one(c,"SELECT name FROM menu_categories WHERE restaurant_id=? AND LOWER(name)=LOWER(?)",(r,name))
            if duplicate and duplicate["name"]!=previous: raise RuleError("Category already exists.")
            if previous:
                self.q(c,"UPDATE menu_categories SET name=?,sort_order=?,active=? WHERE restaurant_id=? AND name=?",(name,sort_order,int(active),r,previous))
                if previous!=name: self.q(c,"UPDATE menu SET category=? WHERE restaurant_id=? AND category=?",(name,r,previous))
            else:
                self.q(c,"INSERT INTO menu_categories VALUES (?,?,?,?)",(r,name,sort_order,int(active)))

    def menu(self,r,available=False,photos=False):
        with self.tx() as c:
            items=self.rows(c,"SELECT m.*,COALESCE(d.diet,'UNSPECIFIED') AS diet,COALESCE(d.featured,0) AS featured,COALESCE(k.active,1) AS category_active"+(",p.image_b64" if photos else "")+" FROM menu m LEFT JOIN menu_categories k ON k.restaurant_id=m.restaurant_id AND k.name=m.category LEFT JOIN menu_item_metadata d ON d.item_id=m.id"+(" LEFT JOIN menu_photos p ON p.item_id=m.id" if photos else "")+" WHERE m.restaurant_id=?"+(" AND m.active=1 AND m.stock>0 AND COALESCE(k.active,1)=1" if available else "")+" ORDER BY COALESCE(k.sort_order,0),m.category,d.featured DESC,m.name",(r,))

            pairs=self.rows(c,"SELECT p.item_id,p.recommended_id FROM menu_item_pairs p JOIN menu m ON m.id=p.item_id JOIN menu n ON n.id=p.recommended_id WHERE m.restaurant_id=? AND n.restaurant_id=? ORDER BY p.recommended_id",(r,r))
            by_id={}
            for pair in pairs: by_id.setdefault(pair["item_id"],[]).append(pair["recommended_id"])
            for item in items: item["recommend_ids"]=by_id.get(item["id"],[])
            return items

    def save_item(self,r,name,category,description,price,stock,item_id=None,active=True,photo_b64=None,diet="UNSPECIFIED",featured=False,recommend_ids=None):
        if not name.strip() or not category.strip() or price<0 or (not item_id and stock<0) or diet not in DIETS:
            raise RuleError("Enter a valid dish, category, price and stock.")
        with self.tx(True) as c:
            self.one(c,"SELECT id FROM restaurants WHERE id=?"+(" FOR UPDATE" if self.url else ""),(r,))
            if not self.one(c,"SELECT name FROM menu_categories WHERE restaurant_id=? AND name=?",(r,category)):
                raise RuleError("Create this category first.")
            if item_id:
                if self.q(c,"UPDATE menu SET name=?,category=?,description=?,price_paise=?,stock=stock+?,active=? WHERE restaurant_id=? AND id=? AND stock+?>=0",(name,category,description,price,stock,int(active),r,item_id,stock)).rowcount!=1:
                    raise RuleError("Menu item not found or stock would become negative.")
            else:
                item_id=ident()
                self.q(c,"INSERT INTO menu VALUES (?,?,?,?,?,?,?,?)",(item_id,r,name,category,description,price,stock,int(active)))
            self.q(c,"INSERT INTO menu_item_metadata VALUES (?,?,?) ON CONFLICT(item_id) DO UPDATE SET diet=excluded.diet,featured=excluded.featured",(item_id,diet,int(featured)))
            if photo_b64=="": self.q(c,"DELETE FROM menu_photos WHERE item_id=?",(item_id,))
            elif photo_b64 is not None: self.q(c,"INSERT INTO menu_photos VALUES (?,?) ON CONFLICT(item_id) DO UPDATE SET image_b64=excluded.image_b64",(item_id,photo_b64))
            if recommend_ids is not None:
                if len(set(recommend_ids))>6 or item_id in recommend_ids:
                    raise RuleError("Choose up to six other dishes to recommend.")
                self.q(c,"DELETE FROM menu_item_pairs WHERE item_id=?",(item_id,))
                for recommended in sorted(set(recommend_ids)):
                    if not self.one(c,"SELECT id FROM menu WHERE restaurant_id=? AND id=?",(r,recommended)):
                        raise RuleError("Recommended dish unavailable.")
                    self.q(c,"INSERT INTO menu_item_pairs VALUES (?,?)",(item_id,recommended))
            return item_id

    def _with_orders(self,c,g):
        g=super()._with_orders(c,g)
        g["payments"]=self.rows(c,"SELECT method,amount_paise,source FROM payment_entries WHERE restaurant_id=? AND bill_type='GROUP' AND bill_id=? ORDER BY line_no",(g["restaurant_id"],g["id"]))
        return g

    def _pay(self,c,g,method,expected_request=None,parts=None):
        was_paid=g["status"] in ("PAID","CLOSED")
        if not was_paid:
            total=self._with_orders(c,g)["total_paise"]
            if parts is not None: validate_parts(parts,total)
        super()._pay(c,g,method,expected_request)
        if not was_paid:
            entries=parts if parts is not None else [(method,total)]
            paid=self.one(c,"SELECT paid_at,business_date FROM orders WHERE visit_id=? AND restaurant_id=? AND payment_status='PAID' LIMIT 1",(g["id"],g["restaurant_id"]))
            self._record_payment(c,g["restaurant_id"],"GROUP",g["id"],entries,"STAFF_DEMO" if parts is not None or method=="CASH" else "SIMULATION",paid["paid_at"],paid["business_date"])

    def _record_payment(self,c,r,kind,bill,parts,source,ts,day):
        for i,(method,amount) in enumerate(parts,1):
            self.q(c,"INSERT INTO payment_entries VALUES (?,?,?,?,?,?,?,?,?,?)",(ident(),r,kind,bill,i,method,amount,source,ts,day))

    def _after_simulated_payment(self,c,o,ts,day):
        self._record_payment(c,o["restaurant_id"],"ORDER",o["id"],[("ONLINE_TEST",o["total_paise"])],"SIMULATION",ts,day)

    def confirm_payment(self,r,gid,expected_request,parts):
        with self.tx(True) as c:
            g=self.one(c,"SELECT * FROM dining_groups WHERE id=? AND restaurant_id=?"+(" FOR UPDATE" if self.url else ""),(gid,r))
            if not g or g["status"]!="BILL_REQUESTED":
                raise RuleError("Bill has already been collected or is unavailable.")
            self._pay(c,g,g["payment_method"],expected_request,parts)

    def pending_takeaways(self,r):
        with self.tx() as c:
            return self.rows(c,"SELECT o.id,o.total_paise,o.created_at,t.collection_token FROM orders o JOIN takeaway_order_tokens t ON t.order_id=o.id LEFT JOIN closed_checkouts x ON x.order_id=o.id WHERE o.restaurant_id=? AND o.status='AWAITING_PAYMENT' AND o.payment_status<>'PAID' AND x.order_id IS NULL ORDER BY o.created_at DESC",(r,))

    def confirm_takeaway_payment(self,r,oid,parts):
        with self.tx(True) as c:
            o=self.one(c,"SELECT o.* FROM orders o WHERE o.restaurant_id=? AND o.id=?"+(" FOR UPDATE" if self.url else ""),(r,oid))
            if not o or o["status"]!="AWAITING_PAYMENT" or o["payment_status"]=="PAID" or not self.one(c,"SELECT order_id FROM takeaway_order_tokens WHERE order_id=?",(oid,)) or self.one(c,"SELECT order_id FROM closed_checkouts WHERE order_id=?",(oid,)):
                raise RuleError("Payment already recorded or takeaway checkout unavailable.")
            validate_parts(parts,o["total_paise"])
            for i in self.rows(c,"SELECT * FROM order_items WHERE order_id=? ORDER BY item_id",(oid,)):
                if self.q(c,"UPDATE menu SET stock=stock-? WHERE id=? AND restaurant_id=? AND active=1 AND stock>=? AND NOT EXISTS (SELECT 1 FROM menu_categories mc WHERE mc.restaurant_id=menu.restaurant_id AND mc.name=menu.category AND mc.active=0)",(i["qty"],i["item_id"],r,i["qty"])).rowcount!=1:
                    raise RuleError("Stock or availability changed. Ask the guest to start a fresh checkout.")
            ts,day=now(),today()
            self.q(c,"UPDATE orders SET payment_status='PAID',payment_ref=?,paid_at=?,business_date=?,status='NEW' WHERE id=?",("staff_demo_"+ident(),ts,day,oid))
            self.q(c,"INSERT INTO order_events VALUES (?,?,?,?)",(ident(),oid,"NEW",ts))
            self._record_payment(c,r,"ORDER",oid,parts,"STAFF_DEMO",ts,day)

    def collection_breakdown(self,r,group_id):
        with self.tx() as c:
            return self.rows(c,"SELECT method,amount_paise,source FROM payment_entries WHERE restaurant_id=? AND bill_type='GROUP' AND bill_id=? ORDER BY line_no",(r,group_id))

    def payment_summary(self,r,start,end=None):
        end=end or start
        if date.fromisoformat(start)>date.fromisoformat(end): raise RuleError("Invalid date range.")
        with self._read_snapshot() as c:
            rows=self.rows(c,"SELECT method,source,amount_paise,bill_type FROM payment_entries WHERE restaurant_id=? AND business_date BETWEEN ? AND ?",(r,start,end))
            # Legacy paid orders only if they do not already have ledger entries.
            legacy=self.rows(c,"""SELECT o.total_paise,o.payment_ref,g.payment_method,CASE WHEN t.order_id IS NULL THEN 'GROUP' ELSE 'ORDER' END AS bill_type
              FROM orders o LEFT JOIN dining_group_orders l ON l.order_id=o.id LEFT JOIN dining_groups g ON g.id=l.group_id
              LEFT JOIN takeaway_order_tokens t ON t.order_id=o.id
              WHERE o.restaurant_id=? AND o.payment_status='PAID' AND o.business_date BETWEEN ? AND ?
              AND NOT EXISTS (SELECT 1 FROM payment_entries p WHERE p.restaurant_id=o.restaurant_id AND ((p.bill_type='GROUP' AND p.bill_id=g.id) OR (p.bill_type='ORDER' AND p.bill_id=o.id)))""",(r,start,end))
            for row in legacy:
                method=row["payment_method"]
                if method not in ("CASH","ONLINE_TEST"):
                    method="ONLINE_TEST" if (row["payment_ref"] or "").startswith("sim_") else "UNKNOWN"
                rows.append({"method":method,"source":"LEGACY","amount_paise":row["total_paise"],"bill_type":row["bill_type"]})
            methods={k:0 for k in PAYMENT_METHODS}
            sources={}
            for row in rows:
                methods[row["method"]]+=row["amount_paise"]
                sources[row["source"]]=sources.get(row["source"],0)+row["amount_paise"]
            sales=self.one(c,"SELECT COALESCE(SUM(o.total_paise),0) AS total,COALESCE(SUM(CASE WHEN t.order_id IS NOT NULL THEN o.total_paise ELSE 0 END),0) AS takeaway FROM orders o LEFT JOIN takeaway_order_tokens t ON t.order_id=o.id WHERE o.restaurant_id=? AND o.payment_status='PAID' AND o.business_date BETWEEN ? AND ?",(r,start,end))
            return {"methods":methods,"sources":sources,"total":sum(methods.values()),"online":sum(methods[k] for k in ONLINE_METHODS),"takeaway":sales["takeaway"],"dine_in":sales["total"]-sales["takeaway"],"difference":sales["total"]-sum(methods.values())}
