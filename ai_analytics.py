"""Safe restaurant analytics: validated query plans, read-only queries and exact
integer-paise calculations. The model never supplies SQL or restaurant IDs."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
from zoneinfo import ZoneInfo
import json
import math
from store import RuleError, today
from v3_store import PAYMENT_METHODS, ONLINE_METHODS

IST=ZoneInfo("Asia/Kolkata")
MAX_ROWS=50000
MAX_RESULT=30
# Dataset definitions describe the semantics, allowed metrics, grouping and
# filters. These are tools, not canned answers.
DATASETS={
    "sales": {
        "description":"Paid order values by collection business date; includes dine-in and takeaway. Not profit.",
        "metrics":{"revenue":"INR","orders":"count","average_ticket":"INR"},
        "dimensions":["total","day","channel","table","hour"],
        "filters":["channel","table"],
        "permissions":("overview","billing"),
    },
    "collections": {
        "description":"Actual stored demo payment entries, plus legacy paid orders without a ledger entry. Online includes GPay; never double count.",
        "metrics":{"collected":"INR","entries":"count"},
        "dimensions":["total","day","method","channel","source","online_group"],
        "filters":["method","channel","source","online_group"],
        "permissions":("overview","billing"),
    },
    "items":{
        "description":"Paid dish quantities and item sales by collection business date, using historical ordered name and unit price; category is current.",
        "metrics":{"quantity":"count","revenue":"INR","tickets":"count"},
        "dimensions":["total","dish","category","day","channel"],
        "filters":["dish","category","channel"],
        "permissions":("overview","billing"),
    },
    "orders":{
        "description":"Submitted kitchen tickets by creation date in IST, including cancelled tickets separately. Status is current. Excludes unsubmitted checkouts.",
        "metrics":{"orders":"count","order_value":"INR","pending_value":"INR","cancelled_value":"INR"},
        "dimensions":["total","day","hour","channel","status","table"],
        "filters":["status","channel","table"],
        "permissions":("overview","billing","kitchen"),
    },
    "kitchen":{
        "description":"Time from first NEW kitchen event to READY for tickets created in selected period. Only orders with both timestamps. Not delivery time.",
        "metrics":{"average_ready_minutes":"minutes","max_ready_minutes":"minutes","completed_tickets":"count"},
        "dimensions":["total","day","channel","ticket","table"],
        "filters":["channel","table","ready_minutes"],
        "permissions":("kitchen","overview"),
    },
    "inventory":{
        "description":"Current menu stock snapshot, not historical. Includes active/inactive items; use active filter. Low stock means <=5 portions.",
        "metrics":{"stock":"count","dishes":"count","low_stock_dishes":"count"},
        "dimensions":["total","dish","category","diet","active"],
        "filters":["dish","category","diet","active","stock"],
        "permissions":("stock","menu","overview"),
    },
    "audit":{
        "description":"Recorded staff activity, grouped by action, employee or role; price and stock changes are derived only from before/after audit entries. Failed attempts remain distinct.",
        "metrics":{"actions":"count","price_changes":"count","stock_changes":"count"},
        "dimensions":["total","day","employee","action","role","dish"],
        "filters":["employee","action","role","dish"],
        "permissions":("audit",),
    },
    "service":{
        "description":"Staff assistance requests by creation date, current status, and observed acknowledgement time when available.",
        "metrics":{"requests":"count","average_ack_minutes":"minutes"},
        "dimensions":["total","day","table","status","reason"],
        "filters":["table","status","reason"],
        "permissions":("service",),
    },
    "pairings":{
        "description":"Pairs of distinct dishes ordered on the same paid ticket; number of shared tickets, not family-wide orders.",
        "metrics":{"paired_tickets":"count"},
        "dimensions":["pair"],
        "filters":["dish"],
        "permissions":("overview","billing"),
    },
    "reconciliation":{
        "description":"Paid order total minus recorded payment collection total; zero means they reconcile. Includes legacy payments.",
        "metrics":{"difference":"INR","paid_total":"INR","collected":"INR"},
        "dimensions":["total","day"],
        "filters":[],
        "permissions":("overview","billing"),
    },
}
DIMENSIONS=sorted({x for d in DATASETS.values() for x in d["dimensions"]})
METRICS=sorted({x for d in DATASETS.values() for x in d["metrics"]})
FIELDS=sorted({x for d in DATASETS.values() for x in d["filters"]})
CHARTS=("auto","bar","line","table")
NUMERIC_FIELDS={"stock","ready_minutes"}
OPS=("equals","contains","gte","lte")

def _iso(d):
    if not isinstance(d,str) or len(d)!=10:
        raise RuleError("Choose an ISO date (YYYY-MM-DD).")
    try: value=date.fromisoformat(d)
    except ValueError as exc: raise RuleError("Invalid report date.") from exc
    if value.isoformat()!=d: raise RuleError("Invalid report date.")
    return value

def validate_query(spec, permissions, reference_day=None):
    """Validate all model-supplied values independently of the JSON schema."""
    keys={"dataset","metric","dimension","start","end","filters","sort","limit","chart"}
    if not isinstance(spec,dict) or set(spec)!=keys: raise RuleError("Invalid analytics request.")
    dataset=spec["dataset"]
    if not isinstance(dataset,str) or dataset not in DATASETS: raise RuleError("Unknown analytics dataset.")
    meta=DATASETS[dataset]
    if not set(meta["permissions"]).intersection(permissions): raise RuleError("You do not have access to that analytics dataset.")
    if not isinstance(spec["metric"],str) or spec["metric"] not in meta["metrics"] or spec["dimension"] not in meta["dimensions"]:
        raise RuleError("That measure or grouping is not available for this dataset.")
    if dataset=="audit" and spec["dimension"]=="dish" and spec["metric"]=="actions":
        raise RuleError("Group price or stock changes by dish instead of all staff actions.")
    start,end=_iso(spec["start"]),_iso(spec["end"])
    current=_iso(reference_day or today())
    if start>end or end>current or (end-start).days>365: raise RuleError("Choose a past or current date range of at most 366 days.")
    if dataset=="inventory" and (start!=current or end!=current):
        raise RuleError("Stock is a current snapshot; historical stock totals are not recorded.")
    if spec["sort"] not in ("highest","lowest","chronological") or spec["chart"] not in CHARTS or type(spec["limit"]) is not int or not 1<=spec["limit"]<=MAX_RESULT:
        raise RuleError("Invalid chart or result options.")
    filters=spec["filters"]
    if not isinstance(filters,list) or len(filters)>3: raise RuleError("Use up to three filters.")
    for f in filters:
        if not isinstance(f,dict) or set(f)!={"field","op","value"} or f["field"] not in meta["filters"] or f["op"] not in OPS or not isinstance(f["value"],str) or not f["value"].strip() or len(f["value"])>100:
            raise RuleError("Invalid analytics filter.")
        if f["field"] in NUMERIC_FIELDS:
            try: val=float(f["value"])
            except ValueError as exc: raise RuleError("Numeric filter requires a number.") from exc
            if not math.isfinite(val) or val<0 or f["op"]=="contains": raise RuleError("Invalid numeric filter.")
        elif f["op"] not in ("equals","contains"): raise RuleError("Text filters support equals or contains.")
    return spec

def bounds(start,end):
    a=datetime.combine(date.fromisoformat(start),datetime.min.time(),tzinfo=IST).astimezone(timezone.utc)
    b=datetime.combine(date.fromisoformat(end)+timedelta(days=1),datetime.min.time(),tzinfo=IST).astimezone(timezone.utc)
    # Existing SmartDine uses UTC ISO text with seconds and +00:00.
    return a.isoformat(timespec="seconds"), b.isoformat(timespec="seconds")

def local_time(ts):
    if not ts: return None
    try:
        value=datetime.fromisoformat(ts)
        if value.tzinfo is None:return None
        return value.astimezone(IST)
    except (ValueError,TypeError):return None

def _timed(row,stamp):
    value=local_time(stamp)
    row["day"]=value.date().isoformat() if value else "Unknown"
    row["hour"]=value.strftime("%H:00") if value else "Unknown"
    return row

def _channel(value): return "Takeaway" if value=="TAKEAWAY" else "Dine-in"

def _query(store,c,sql,args):
    rows=store.rows(c,sql+" LIMIT ?",(*args,MAX_ROWS+1))
    if len(rows)>MAX_ROWS: raise RuleError("This query has more than 50,000 records. Please use a shorter date range.")
    return rows

PAID_QUERY="""SELECT o.id,o.total_paise,o.business_date,o.paid_at,t.label AS "table",
 CASE WHEN p.order_id IS NULL THEN 'DINE_IN' ELSE 'TAKEAWAY' END AS order_type
 FROM orders o JOIN dining_tables t ON t.id=o.table_id
 LEFT JOIN takeaway_order_tokens p ON p.order_id=o.id
 WHERE o.restaurant_id=? AND o.payment_status='PAID' AND o.business_date BETWEEN ? AND ?"""
def paid(store,c,r,start,end):
    rows=_query(store,c,PAID_QUERY,(r,start,end))
    for row in rows:
        _timed(row,row["paid_at"]);row["day"]=row["business_date"];row["channel"]=_channel(row["order_type"])
    return rows

def collections(store,c,r,start,end):
    # Each ledger line represents a payment, not an order item. A group ledger
    # is joined once by its bill ID, and legacy orders with a ledger are excluded.
    rows=_query(store,c,"""SELECT p.method,p.amount_paise,p.source,p.business_date,
      CASE WHEN p.bill_type='ORDER' AND t.order_id IS NOT NULL THEN 'TAKEAWAY' ELSE 'DINE_IN' END AS order_type
      FROM payment_entries p LEFT JOIN takeaway_order_tokens t ON p.bill_type='ORDER' AND t.order_id=p.bill_id
      WHERE p.restaurant_id=? AND p.business_date BETWEEN ? AND ?""",(r,start,end))
    legacy=_query(store,c,"""SELECT o.total_paise AS amount_paise,o.business_date,o.payment_ref,g.payment_method,
      CASE WHEN t.order_id IS NULL THEN 'DINE_IN' ELSE 'TAKEAWAY' END AS order_type
      FROM orders o LEFT JOIN dining_group_orders l ON l.order_id=o.id
      LEFT JOIN dining_groups g ON g.id=l.group_id LEFT JOIN takeaway_order_tokens t ON t.order_id=o.id
      WHERE o.restaurant_id=? AND o.payment_status='PAID' AND o.business_date BETWEEN ? AND ?
      AND NOT EXISTS (SELECT 1 FROM payment_entries p WHERE p.restaurant_id=o.restaurant_id
      AND ((p.bill_type='GROUP' AND p.bill_id=g.id) OR (p.bill_type='ORDER' AND p.bill_id=o.id)))""",(r,start,end))
    for x in legacy:
        method=x.pop("payment_method")
        if method not in ("CASH","ONLINE_TEST"):
            method="ONLINE_TEST" if (x.get("payment_ref") or "").startswith("sim_") else "UNKNOWN"
        x.pop("payment_ref",None);x.update(method=method,source="LEGACY")
        rows.append(x)
    if len(rows)>MAX_ROWS:raise RuleError("Please use a shorter payment date range.")
    for row in rows:
        method=row["method"]
        row.update(day=row["business_date"],channel=_channel(row["order_type"]),
                   method=PAYMENT_METHODS.get(method,method),
                   online_group="Online" if method in ONLINE_METHODS else ("Cash" if method=="CASH" else "Other / unknown"))
    return rows

def items(store,c,r,start,end):
    rows=_query(store,c,"""SELECT i.order_id,i.name AS dish,i.qty,i.unit_paise,m.category,o.business_date,
      CASE WHEN t.order_id IS NULL THEN 'DINE_IN' ELSE 'TAKEAWAY' END AS order_type
      FROM order_items i JOIN orders o ON o.id=i.order_id
      JOIN menu m ON m.id=i.item_id AND m.restaurant_id=o.restaurant_id
      LEFT JOIN takeaway_order_tokens t ON t.order_id=o.id
      WHERE o.restaurant_id=? AND o.payment_status='PAID' AND o.business_date BETWEEN ? AND ?""",(r,start,end))
    for row in rows:row.update(day=row["business_date"],channel=_channel(row["order_type"]))
    return rows

def orders(store,c,r,start,end):
    a,b=bounds(start,end)
    rows=_query(store,c,"""SELECT o.id,o.status,o.total_paise,o.payment_status,o.created_at,t.label AS "table",
      CASE WHEN p.order_id IS NULL THEN 'DINE_IN' ELSE 'TAKEAWAY' END AS order_type,
      CASE WHEN x.order_id IS NULL THEN 0 ELSE 1 END AS cancelled
      FROM orders o JOIN dining_tables t ON t.id=o.table_id
      LEFT JOIN takeaway_order_tokens p ON p.order_id=o.id
      LEFT JOIN cancelled_group_orders x ON x.order_id=o.id
      LEFT JOIN dining_group_orders g ON g.order_id=o.id
      WHERE o.restaurant_id=? AND o.created_at>=? AND o.created_at<?
      AND (o.payment_status='PAID' OR g.order_id IS NOT NULL OR x.order_id IS NOT NULL)""",(r,a,b))
    for row in rows:
        _timed(row,row["created_at"]);row["channel"]=_channel(row["order_type"])
        if row["cancelled"]:row["status"]="CANCELLED"
    return rows

def kitchen(store,c,r,start,end):
    a,b=bounds(start,end)
    rows=_query(store,c,"""SELECT o.id,o.created_at,t.label AS "table",
      CASE WHEN p.order_id IS NULL THEN 'DINE_IN' ELSE 'TAKEAWAY' END AS order_type,
      MIN(CASE WHEN e.status='NEW' THEN e.occurred_at ELSE NULL END) AS new_at,
      MIN(CASE WHEN e.status='READY' THEN e.occurred_at ELSE NULL END) AS ready_at
      FROM orders o JOIN dining_tables t ON t.id=o.table_id JOIN order_events e ON e.order_id=o.id
      LEFT JOIN takeaway_order_tokens p ON p.order_id=o.id
      WHERE o.restaurant_id=? AND o.created_at>=? AND o.created_at<?
      GROUP BY o.id,o.created_at,t.label,p.order_id""",(r,a,b))
    result=[]
    for row in rows:
        a1,b1=local_time(row["new_at"]),local_time(row["ready_at"])
        if a1 and b1 and b1>=a1:
            row.update(ready_minutes=(b1-a1).total_seconds()/60,channel=_channel(row["order_type"]),ticket=row["id"][:8].upper())
            _timed(row,row["created_at"]);result.append(row)
    return result

def inventory(store,c,r):
    rows=_query(store,c,"""SELECT m.name AS dish,m.category,m.stock,m.active,
      COALESCE(d.diet,'UNSPECIFIED') AS diet FROM menu m
      LEFT JOIN menu_item_metadata d ON d.item_id=m.id WHERE m.restaurant_id=?""",(r,))
    for row in rows:
        row["active"]="Active" if row["active"] else "Inactive"
    return rows

def audit(store,c,r,start,end,metric):
    a,b=bounds(start,end)
    rows=_query(store,c,"""SELECT actor_name AS employee,role_name AS role,action,occurred_at,old_value,new_value
      FROM audit_log WHERE restaurant_id=? AND occurred_at>=? AND occurred_at<?""",(r,a,b))
    out=[]
    for row in rows:
        _timed(row,row["occurred_at"])
        if metric=="actions":
            row.pop("old_value",None);row.pop("new_value",None);out.append(row);continue
        # Select only the changed price/stock value, not full log payloads.
        if row["action"] not in ("save_item","set_stock"):continue
        try: prev=json.loads(row["old_value"]);new=json.loads(row["new_value"])
        except (ValueError,TypeError):continue
        column="price_paise" if metric=="price_changes" else "stock"
        for key,after in new.items():
            before=prev.get(key)
            if not key.startswith("menu:") or not isinstance(before,dict) or not isinstance(after,dict) or column not in before or column not in after or before[column]==after[column]:continue
            if type(before[column]) is not int or type(after[column]) is not int:continue
            unit=100 if metric=="price_changes" else 1
            out.append({k:row[k] for k in ("employee","role","action","day","occurred_at")}|
                       {"dish":after.get("name","Unknown"),"previous":before[column]/unit,"new":after[column]/unit})
    return out

def service(store,c,r,start,end):
    a,b=bounds(start,end)
    rows=_query(store,c,"""SELECT t.label AS "table",s.status,s.reason,s.created_at,s.acknowledged_at
      FROM service_requests s JOIN dining_tables t ON t.id=s.table_id
      WHERE t.restaurant_id=? AND s.created_at>=? AND s.created_at<?""",(r,a,b))
    for row in rows:
        _timed(row,row["created_at"]);a1,b1=local_time(row["created_at"]),local_time(row["acknowledged_at"])
        row["ack_minutes"]=(b1-a1).total_seconds()/60 if a1 and b1 and b1>=a1 else None
    return rows

def pairings(rows):
    dishes=defaultdict(set)
    for r in rows:dishes[r["order_id"]].add(r["dish"])
    out=[]
    for names in dishes.values():
        # Avoid an unbounded number of combinations on very large tickets.
        if len(names)>50: raise RuleError("Pair analysis cannot process tickets with more than 50 distinct dishes.")
        for a,b in combinations(sorted(names),2):
            out.append({"pair":a+" + "+b,"dish_set":(a,b)})
            if len(out)>MAX_ROWS:raise RuleError("Pair analysis is large; use a shorter date range.")
    return out

def _matches(row,f):
    field,op,value=f["field"],f["op"],f["value"].strip()
    vals=row.get("dish_set") if field=="dish" and "dish_set" in row else (row.get(field),)
    for raw in vals:
        if raw is None:continue
        if field in NUMERIC_FIELDS:
            actual,target=float(raw),float(value)
            if op=="gte" and actual>=target or op=="lte" and actual<=target or op=="equals" and actual==target:return True
        else:
            actual,target=str(raw).casefold(),value.casefold()
            # Understand either provider code or display name.
            if field=="method":target=PAYMENT_METHODS.get(value.upper(),value).casefold()
            if op=="equals" and actual==target or op=="contains" and target in actual:return True
    return False

def _measure(dataset,metric,rows):
    if dataset=="sales":
        total=sum(r["total_paise"] for r in rows)
        return total/100 if metric=="revenue" else (len(rows) if metric=="orders" else (round(total/len(rows)/100,2) if rows else None))
    if dataset=="collections":return sum(r["amount_paise"] for r in rows)/100 if metric=="collected" else len(rows)
    if dataset=="items":
        if metric=="quantity":return sum(r["qty"] for r in rows)
        if metric=="tickets":return len({r["order_id"] for r in rows})
        return sum(r["qty"]*r["unit_paise"] for r in rows)/100
    if dataset=="orders":
        if metric=="orders":return len(rows)
        if metric=="pending_value":rows=[r for r in rows if r["payment_status"]=="PENDING" and not r["cancelled"]]
        elif metric=="cancelled_value":rows=[r for r in rows if r["cancelled"]]
        else:rows=[r for r in rows if not r["cancelled"]]
        return sum(r["total_paise"] for r in rows)/100
    if dataset=="kitchen":
        values=[r["ready_minutes"] for r in rows]
        if metric=="completed_tickets":return len(values)
        return round((max(values) if metric=="max_ready_minutes" else sum(values)/len(values)),2) if values else None
    if dataset=="inventory":
        if metric=="stock":return sum(r["stock"] for r in rows)
        if metric=="low_stock_dishes":return sum(r["stock"]<=5 and r["active"]=="Active" for r in rows)
        return len(rows)
    if dataset in ("audit","pairings"):return len(rows)
    if dataset=="service":
        if metric=="requests":return len(rows)
        values=[r["ack_minutes"] for r in rows if r["ack_minutes"] is not None]
        return round(sum(values)/len(values),2) if values else None
    if dataset=="reconciliation":
        paid_total=sum(r["paid"] for r in rows);collected=sum(r["collected"] for r in rows)
        return {"difference":(paid_total-collected)/100,"paid_total":paid_total/100,"collected":collected/100}[metric]
    raise RuleError("Unknown measure.")

def execute_query(store,c,r,spec,permissions):
    spec=validate_query(spec,permissions)
    d,metric,dim=spec["dataset"],spec["metric"],spec["dimension"]
    start,end=spec["start"],spec["end"]
    if d=="inventory":rows=inventory(store,c,r)
    elif d=="audit":rows=audit(store,c,r,start,end,metric)
    elif d=="pairings":rows=pairings(items(store,c,r,start,end))
    elif d=="sales":rows=paid(store,c,r,start,end)
    elif d=="reconciliation":
        # Integer-paise reconciliation, grouped at business date.
        by_day=defaultdict(lambda:{"paid":0,"collected":0})
        for x in paid(store,c,r,start,end):by_day[x["day"]]["paid"]+=x["total_paise"]
        for x in collections(store,c,r,start,end):by_day[x["day"]]["collected"]+=x["amount_paise"]
        rows=[{"day":day,**totals} for day,totals in by_day.items()]
    else:rows={"collections":collections,"items":items,"orders":orders,"kitchen":kitchen,"service":service}[d](store,c,r,start,end)
    rows=[x for x in rows if all(_matches(x,f) for f in spec["filters"])]
    groups=defaultdict(list)
    if dim=="total":groups["Total"]=rows
    else:
        for row in rows:
            value=row.get(dim)
            if value is not None:groups[str(value)].append(row)
        # Date-series counts and money totals show missing business days as 0;
        # averages with no observations remain None, never fabricated zeros.
        if dim=="day":
            day=date.fromisoformat(start);last=date.fromisoformat(end)
            while day<=last:groups.setdefault(day.isoformat(),[]);day+=timedelta(days=1)
    records=[{"label":label,"value":_measure(d,metric,group),"observations":len(group)} for label,group in groups.items()]
    if spec["sort"]=="chronological":records.sort(key=lambda x:x["label"])
    else:records.sort(key=lambda x:(x["value"] is None,-x["value"] if x["value"] is not None and spec["sort"]=="highest" else (x["value"] or 0),x["label"]))
    result={"dataset":d,"metric":metric,"dimension":dim,"start":start,"end":end,"unit":DATASETS[d]["metrics"][metric],
            "definition":DATASETS[d]["description"],"rows":records[:spec["limit"]],"total":_measure(d,metric,rows),
            "matched_records":len(rows),"groups_total":len(records),"chart":spec["chart"],"filters":spec["filters"],"sort":spec["sort"]}
    if d=="audit" and metric in ("price_changes","stock_changes"):
        # Details stay in the authenticated UI; never send to external API.
        result["local_details"]=[{k:x[k] for k in ("employee","dish","occurred_at","previous","new")} for x in sorted(rows,key=lambda v:v["occurred_at"],reverse=True)[:30]]
    return result
