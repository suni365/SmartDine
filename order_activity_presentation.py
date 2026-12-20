"""Premium presentation for the existing paid order activity records."""
import base64
import html
from pathlib import Path

IMAGE=Path(__file__).resolve().parent/"assets"/"order-activity-header.jpg"
STATES=("NEW","PREPARING","READY","SERVED")
LABELS={"NEW":"New","PREPARING":"Preparing","READY":"Ready","SERVED":"Completed"}
TONES={"NEW":"new","PREPARING":"prep","READY":"ready","SERVED":"done"}


def activity_styles():
    try:
        photo=base64.b64encode(IMAGE.read_bytes()).decode("ascii")
        art=f'.sd-order-art{{background-image:url("data:image/jpeg;base64,{photo}")}}'
    except OSError:
        art=""
    return """<style>
.sd-order-header{display:flex;gap:1rem;align-items:center;border-bottom:1px solid #d6ad6170;padding-bottom:1rem;}
.sd-order-header-text{flex:1;min-width:0;}
.sd-order-header h2{font-size:clamp(1.4rem,3vw,2.05rem);color:#fff;line-height:1.2;margin:0;padding:0;font-weight:800;}
.sd-order-header p{color:#dbe8ef;font-size:.95rem;margin:.5rem 0 0;}
.sd-order-art{flex:0 0 min(34%,220px);aspect-ratio:1.55;background:#14475b center/cover no-repeat;border:1px solid #d6ad61;border-radius:12px;}
.sd-order-summary{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.65rem;}
.sd-order-mini{padding:.75rem;background:#132f49;border:1px solid #355975;border-top:3px solid var(--state);border-radius:12px;min-width:0;}
.sd-order-mini span{display:block;color:#e8f1fa;font-size:.9rem;font-weight:650;}
.sd-order-mini strong{display:block;color:#fff;font-size:clamp(1.2rem,2.5vw,1.85rem);font-weight:850;margin-top:.15rem;}
.sd-order-new{--state:#5d9dff;--pill:#173e75;}
.sd-order-prep{--state:#ffc078;--pill:#88420f;}
.sd-order-ready{--state:#59e2a7;--pill:#076448;}
.sd-order-done{--state:#d2e0ed;--pill:#435a6c;}
.sd-order-other{--state:#d2e0ed;--pill:#435a6c;}
.sd-activity-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.8rem;}
.sd-activity-card{padding:1rem;background:linear-gradient(145deg,#1a354e,#102b40);border:1px solid #45617a;border-left:4px solid var(--state);border-radius:13px;min-width:0;color:#fff;box-sizing:border-box;}
.sd-activity-head{display:flex;justify-content:space-between;align-items:flex-start;gap:.55rem;flex-wrap:wrap;}
.sd-activity-table{font-weight:800;font-size:1.1rem;color:#fff;overflow-wrap:anywhere;}
.sd-activity-ref{color:#c9d9e8;font-size:.83rem;margin-top:.25rem;overflow-wrap:anywhere;}
.sd-activity-status{display:inline-block;background:var(--pill);color:#fff;border:1px solid var(--state);padding:.3rem .55rem;border-radius:7px;font-size:.85rem;font-weight:750;white-space:nowrap;}
.sd-activity-items{list-style:none;margin:.75rem 0;padding:0;max-width:100%;}
.sd-activity-items li{padding:.35rem 0;color:#e4edf6;line-height:1.4;border-top:1px solid #35516a;overflow-wrap:anywhere;}
.sd-activity-footer{display:flex;gap:.45rem;align-items:center;justify-content:space-between;border-top:1px solid #d7af6566;padding-top:.7rem;flex-wrap:wrap;}
.sd-activity-footer span{color:#dbe8ef;font-size:.87rem;}
.sd-activity-footer strong{color:#f4cf87;font-size:1.35rem;font-weight:850;font-variant-numeric:tabular-nums;}
.st-key-sd_order_activity [data-testid="stWidgetLabel"] p{color:#e8f1fa;font-weight:650;}
.st-key-sd_order_activity [data-baseweb="select"]>div{background:#fff;color:#14233e;}
.st-key-sd_order_activity [data-baseweb="select"] svg{color:#14233e;}
@media(max-width:600px){.sd-order-summary{grid-template-columns:repeat(2,minmax(0,1fr));}.sd-activity-grid{grid-template-columns:1fr;}.sd-order-art{flex-basis:29%;aspect-ratio:1;}}
</style>"""+"<style>"+art+"</style>"


def activity_header(day,count):
    return ('<div class="sd-order-header"><div class="sd-order-header-text"><h2>Order Activity</h2>'
            f'<p>{html.escape(day)} · {count} paid test order(s)</p></div><div class="sd-order-art" aria-hidden="true"></div></div>')


def activity_summary(records):
    return '<div class="sd-order-summary">'+''.join(
        f'<div class="sd-order-mini sd-order-{TONES[state]}"><span>{LABELS[state]}</span>'
        f'<strong>{sum(o["status"]==state for o in records)}</strong></div>' for state in STATES)+'</div>'


def activity_filter(records,choice):
    if choice=="All statuses":
        return records
    return [o for o in records if LABELS.get(o["status"])==choice]


def order_cards(records,money,status_text,channel_name):
    cards=[]
    for o in records:
        tone=TONES.get(o["status"],"other")
        table=html.escape(str(o["label"]))
        channel=html.escape(channel_name(o["order_type"]))
        ref=html.escape(str(o["id"])[:8].upper())
        status=html.escape(status_text(o))
        items="".join(f'<li>{int(i["qty"])} × {html.escape(str(i["name"]))}</li>' for i in o["items"])
        amount=html.escape(money(o["total_paise"]))
        cards.append(f'<article class="sd-activity-card sd-order-{tone}"><div class="sd-activity-head">'
                     f'<div><div class="sd-activity-table">{table} · {channel}</div><div class="sd-activity-ref">Order #{ref}</div></div>'
                     f'<span class="sd-activity-status">{status}</span></div><ul class="sd-activity-items">{items}</ul>'
                     f'<div class="sd-activity-footer"><span>Paid (test)</span><strong>{amount}</strong></div></article>')
    return '<div class="sd-activity-grid">'+''.join(cards)+'</div>'
