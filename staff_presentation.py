"""Visual design for the four operational staff workspaces."""
import base64
import html
from pathlib import Path

PHOTO=Path(__file__).resolve().parent/"assets"/"staff-workspaces.jpg"
EXTRA_PHOTO=Path(__file__).resolve().parent/"assets"/"branding-service.jpg"
WORKSPACES={
    "Menu & stock":("Menu & Inventory","Manage dishes, pricing, photos and availability","menu"),
    "Tables & QR":("Tables & QR","Create dining tables, manage seating and generate scan-to-order codes","qr"),
    "Kitchen":("Kitchen Live Queue","Track and prepare incoming orders in real time","kitchen"),
    "Billing":("Billing & Payments","Manage dining group bills, simulated collections and receipts","billing"),
    "Branding":("Restaurant Branding","Personalize your restaurant name, tagline and logo","branding"),
    "Service bell":("Service Bell","Monitor, acknowledge and resolve customer assistance requests","service"),
}


def workspace_styles():
    try:
        data=base64.b64encode(PHOTO.read_bytes()).decode("ascii")
        photo_css=f'.sd-workspace-art{{background-image:url("data:image/jpeg;base64,{data}")}}'
    except OSError:
        photo_css=""
    try:
        extra=base64.b64encode(EXTRA_PHOTO.read_bytes()).decode("ascii")
        photo_css+=f'.sd-art-branding,.sd-art-service{{background-image:url("data:image/jpeg;base64,{extra}");background-size:200% auto;}}'
    except OSError:
        pass
    return """<style>
.sd-workspace-hero{display:flex;gap:1.2rem;align-items:center;padding:clamp(1rem,3vw,2rem);border:1px solid #d7af65;border-radius:20px;background:radial-gradient(ellipse at top right,#15534e,transparent 65%),linear-gradient(115deg,#081e35,#12364d);color:#fff;box-shadow:0 8px 24px #12233e25;}
.sd-workspace-copy{flex:1;min-width:0;}
.sd-workspace-logo{width:52px;height:52px;object-fit:contain;border-radius:10px;background:#fff;float:right;margin-left:.6rem;}
.sd-workspace-brand{font-size:1rem;font-weight:800;letter-spacing:.05em;color:#fff;}
.sd-workspace-brand span{color:#f5ca79;}
.sd-workspace-copy h1{font-size:clamp(1.65rem,4vw,2.8rem);line-height:1.2;font-weight:850;color:#fff;padding:0;margin:.5rem 0;}
.sd-workspace-copy p{font-size:1rem;line-height:1.45;color:#e5edf5;margin:.25rem 0;overflow-wrap:anywhere;}
.sd-workspace-art{flex:0 0 min(40%,350px);aspect-ratio:16/9;background-color:#164653;background-size:200% 200%;background-repeat:no-repeat;border:1px solid #d7af65;border-radius:13px;}
.sd-art-branding{background-position:0% 50%;}.sd-art-service{background-position:100% 50%;}.sd-art-menu{background-position:0 0;}.sd-art-qr{background-position:100% 0;}.sd-art-kitchen{background-position:0 100%;}.sd-art-billing{background-position:100% 100%;}
.st-key-sd_workspace [data-testid="stForm"]{border-radius:14px;border:1px solid #b8c6d6;padding:clamp(.8rem,2vw,1.2rem);}
.st-key-sd_workspace [data-testid="stWidgetLabel"] p{font-weight:700;}
.st-key-sd_workspace [data-testid="stFormSubmitButton"] button[kind="primary"]{background:#087253;border-color:#087253;color:#fff;min-height:46px;}
.st-key-sd_workspace [data-testid="stFormSubmitButton"] button[kind="primary"]:hover{background:#045a43;border-color:#045a43;color:#fff;}
.sd-workspace-section{background:linear-gradient(100deg,#0b2440,#145452);color:#fff;border-left:4px solid #e4b964;border-radius:10px;padding:.8rem 1rem;margin:.2rem 0 .5rem;}
.sd-workspace-section h2{font-size:clamp(1.15rem,2.5vw,1.55rem);color:#fff;font-weight:800;margin:0;padding:0;}
.sd-workspace-section p{color:#e5edf5;margin:.25rem 0 0;font-size:.93rem;}
.sd-workspace-process{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.7rem;}
.sd-workspace-step{padding:.8rem 1rem;border-radius:12px;border:1px solid #45637a;min-width:0;background:#143650;color:#fff;box-sizing:border-box;}
.sd-workspace-step strong{display:block;color:#fff;font-size:1.08rem;overflow-wrap:anywhere;}
.sd-workspace-step span{display:block;color:#e5edf5;font-size:.87rem;margin-top:.2rem;line-height:1.4;}
.sd-workspace-step b{display:block;color:#fff;font-size:1.9rem;line-height:1.2;margin-top:.35rem;}
.sd-step-blue{background:#174476;}.sd-step-amber{background:#8a4918;}.sd-step-green{background:#076348;}
.sd-stock-overview{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.7rem;margin:.2rem 0 .65rem;}
.sd-stock-overview div{background:#0d304a;border:1px solid #d7af65;border-radius:12px;padding:.75rem .9rem;color:#fff;}
.sd-stock-overview span{display:block;font-size:.9rem;color:#e6eef5;}
.sd-stock-overview strong{font-size:1.65rem;color:#ffe098;}
.sd-stock-table-wrap{overflow-x:auto;border-radius:12px;border:1px solid #c1ccd6;}
.sd-stock-table{width:100%;border-collapse:collapse;line-height:1.5;min-width:550px;}
.sd-stock-table th{padding:12px;color:#fff;background:#112c48;text-align:left;font-size:1rem;white-space:nowrap;}
.sd-stock-table td{padding:10px 12px;color:#152d47;background:#fff;border-bottom:1px solid #d5dee9;font-weight:650;}
.sd-stock-table tr:nth-child(even) td{background:#eff5fa;}
.sd-stock-badge{display:inline-flex;align-items:center;gap:.35rem;white-space:nowrap;padding:.35rem .65rem;border-radius:7px;font-weight:750;color:#fff;}
.sd-count-critical{background:#a11f2f;}.sd-count-low{background:#955016;}.sd-count-good{background:#07654b;}
.sd-count-critical i{width:9px;height:9px;border-radius:50%;background:#fff;animation:sd-staff-stock-pulse 1.5s ease-in-out infinite;}
@keyframes sd-staff-stock-pulse{0%,100%{opacity:1}50%{opacity:.45}}
@media(prefers-reduced-motion:reduce){.sd-count-critical i{animation:none}}
[class*="st-key-sd_kitchen_card_"]{border-left:5px solid #4889d7!important;border-radius:14px!important;}
[class*="st-key-sd_kitchen_card_preparing_"]{border-left-color:#dc8b3e!important;}
[class*="st-key-sd_kitchen_card_ready_"]{border-left-color:#24a36a!important;}
[class*="st-key-sd_qr_card_"]{border:1px solid #d6ad61!important;border-radius:15px!important;}
[class*="st-key-sd_qr_card_"] [data-testid="stImage"]{background:#fff;border-radius:10px;max-width:100%;padding:.55rem;display:flex;justify-content:center;}
[class*="st-key-sd_qr_card_"] [data-testid="stImage"] img{max-width:100%;height:auto;}
@media(max-width:600px){.sd-workspace-hero{flex-direction:column;align-items:stretch;border-radius:14px;}.sd-workspace-art{flex:auto;width:100%;aspect-ratio:16/9;}.sd-stock-overview,.sd-workspace-process{grid-template-columns:1fr;}.sd-workspace-step{padding:.65rem .8rem;}}
</style>"""+"<style>"+photo_css+"</style>"


def workspace_header(page,brand):
    title,subtitle,art=WORKSPACES[page]
    logo=brand.get("logo_b64")
    logo_html=(f'<img class="sd-workspace-logo" alt="Restaurant logo" src="data:image/jpeg;base64,{html.escape(logo,quote=True)}">') if logo else ""
    tagline=html.escape(str(brand.get("tagline") or ""))
    return ('<div class="sd-workspace-hero"><div class="sd-workspace-copy">'+logo_html+'<div class="sd-workspace-brand">AIOLUTION <span>SmartDine</span></div>'
            f'<h1>{html.escape(title)}</h1><p><strong>{html.escape(str(brand["name"]))}</strong></p>'
            f'<p>{html.escape(subtitle)}</p>'+(f'<p>{tagline}</p>' if tagline else "")+f'</div><div class="sd-workspace-art sd-art-{art}" aria-hidden="true"></div></div>')


def section_header(title,subtitle=""):
    return f'<div class="sd-workspace-section"><h2>{html.escape(title)}</h2>'+ (f'<p>{html.escape(subtitle)}</p>' if subtitle else "")+'</div>'


def process_steps(steps):
    tones=("blue","amber","green")
    return '<div class="sd-workspace-process">'+''.join(
        f'<div class="sd-workspace-step sd-step-{tone}"><strong>{html.escape(title)}</strong>'
        f'<span>{html.escape(detail)}</span>'+ (f'<b>{html.escape(str(count))}</b>' if count is not None else "")+'</div>'
        for tone,(title,detail,count) in zip(tones,steps))+'</div>'


def stock_totals(items):
    values=(("Menu items",len(items)),("Low stock (1–5)",sum(0<i["stock"]<=5 for i in items)),("Out of stock",sum(i["stock"]<=0 for i in items)))
    return '<div class="sd-stock-overview">'+''.join(f'<div><span>{title}</span><strong>{count}</strong></div>' for title,count in values)+'</div>'


def inventory_table(items,money):
    rows=[]
    for item in items:
        qty=int(item["stock"])
        tone="critical" if qty<=0 else "low" if qty<=5 else "good"
        status="Out of stock" if qty<=0 else "Low stock" if qty<=5 else "In stock"
        dot='<i aria-hidden="true"></i>' if qty<=0 else ""
        fields=(item["name"],item["category"],money(item["price_paise"]))
        cells="".join(f'<td>{html.escape(str(v))}</td>' for v in fields)
        rows.append(f'<tr>{cells}<td><span class="sd-stock-badge sd-count-{tone}">{dot}{qty} · {status}</span></td>'
                    f'<td>{"Visible" if item["active"] and qty>0 else "Hidden"}</td></tr>')
    return ('<div class="sd-stock-table-wrap"><table class="sd-stock-table"><thead><tr>'
            '<th scope="col">Dish</th><th scope="col">Category</th><th scope="col">Price</th>'
            '<th scope="col">Stock (portions)</th><th scope="col">Customer menu</th></tr></thead><tbody>'
            + "".join(rows)+'</tbody></table></div>')
