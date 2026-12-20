"""Owner analytics visuals; all metrics are derived from existing query results."""
import base64
from datetime import date
import html
from pathlib import Path

import altair as alt

IMAGE = Path(__file__).resolve().parent / "assets" / "analytics-headers.jpg"


def analytics_styles():
    try:
        photo = base64.b64encode(IMAGE.read_bytes()).decode("ascii")
        photo_rule = f'.sd-analytics-art{{background-image:url("data:image/jpeg;base64,{photo}")}}'
    except OSError:
        photo_rule = ""
    return """<style>
.st-key-sd_sales,.st-key-sd_stock,.st-key-sd_order_activity {
    border:1px solid #d6ad61;border-radius:20px;padding:clamp(1rem,3vw,1.8rem);
    background:radial-gradient(ellipse at top right,#153f56,transparent 56%),#091f35;
    color:#fff;box-shadow:0 8px 25px #071b3320;
}
.sd-analytics-heading{display:flex;align-items:stretch;gap:1rem;border-bottom:1px solid #d6ad6170;padding-bottom:1rem;}
.sd-analytics-title{flex:1;min-width:0;align-self:center;}
.sd-analytics-title h2,.st-key-sd_order_activity h2{font-size:clamp(1.4rem,3vw,2.05rem);line-height:1.2;color:#fff;margin:0;padding:0;font-weight:800;}
.sd-analytics-title p{font-size:.95rem;color:#dbe8ef;margin:.5rem 0 0;line-height:1.4;}
.sd-analytics-art{flex:0 0 min(34%,220px);aspect-ratio:1.55;background-color:#14475b;background-size:200% auto;background-repeat:no-repeat;border:1px solid #d6ad61;border-radius:12px;}
.sd-analytics-sales{background-position:0% 50%;}.sd-analytics-stock{background-position:100% 50%;}
.sd-analytics-summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.75rem;}
.sd-analytics-chip{padding:.85rem 1rem;background:#132f49;border:1px solid #355975;border-radius:12px;min-width:0;}
.sd-analytics-chip span{display:block;color:#dcebf4;font-size:.9rem;font-weight:650;}
.sd-analytics-chip strong{display:block;color:#ffd182;font-size:clamp(1.1rem,2.2vw,1.7rem);font-weight:850;overflow-wrap:anywhere;margin-top:.25rem;}
.st-key-sd_sales [data-testid="stCaptionContainer"] p,.st-key-sd_stock [data-testid="stCaptionContainer"] p,.st-key-sd_order_activity [data-testid="stCaptionContainer"] p{color:#dcebf4;}
.st-key-sd_sales [data-testid="stExpander"] summary {background:#eaf2f8;color:#14233e;border-radius:9px;}
.st-key-sd_sales [data-testid="stExpander"] summary p,.st-key-sd_sales [data-testid="stExpander"] summary svg {color:#14233e;}
.sd-stock-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:.8rem;align-items:center;border-radius:12px;padding:.8rem .95rem;border:1px solid #a36a26;background:#563b18;margin-top:.55rem;}
.sd-stock-row.critical{background:#641d28;border-color:#f27d86;}
.sd-stock-row .sd-stock-item{font-weight:750;color:#fff;font-size:1.05rem;overflow-wrap:anywhere;}
.sd-stock-row .sd-stock-state{display:flex;gap:.45rem;align-items:center;color:#fff;font-weight:750;font-size:.8rem;margin-bottom:.25rem;}
.sd-stock-row .sd-stock-count{text-align:right;color:#fff;white-space:nowrap;font-weight:750;}
.sd-stock-row .sd-stock-count strong{display:block;font-size:1.55rem;font-variant-numeric:tabular-nums;}
.sd-stock-row .sd-alert-dot{display:inline-block;width:10px;height:10px;background:#ffcb72;border-radius:50%;flex:none;}
.sd-stock-row.critical .sd-alert-dot{background:#ff9696;animation:sd-analytics-pulse 1.5s ease-in-out infinite;}
@keyframes sd-analytics-pulse{0%,100%{opacity:1;box-shadow:0 0 0 0 #ffb4b466}50%{opacity:.6;box-shadow:0 0 0 5px #ffb4b400}}
@media(prefers-reduced-motion:reduce){.sd-stock-row.critical .sd-alert-dot{animation:none}}
.st-key-sd_stock [data-testid="stButton"] button,.st-key-sd_order_activity [data-testid="stDownloadButton"] button {background:#f5d28c!important;color:#12233e!important;border:1px solid #d7af65!important;min-height:44px;font-weight:750;}
.st-key-sd_stock button:focus-visible,.st-key-sd_order_activity button:focus-visible {outline:3px solid white;outline-offset:2px;}
@media(max-width:600px){.sd-analytics-heading{gap:.6rem;}.sd-analytics-art{flex-basis:29%;aspect-ratio:1;}.sd-analytics-summary{grid-template-columns:1fr;gap:.5rem;}.sd-analytics-chip{padding:.6rem .8rem;}}
</style>""" + "<style>" + photo_rule + "</style>"


def analytics_header(title, subtitle, art):
    return (f'<div class="sd-analytics-heading"><div class="sd-analytics-title"><h2>{html.escape(title)}</h2>'
            f'<p>{html.escape(subtitle)}</p></div><div class="sd-analytics-art sd-analytics-{art}" aria-hidden="true"></div></div>')


def _summary(items):
    return '<div class="sd-analytics-summary">' + "".join(
        f'<div class="sd-analytics-chip"><span>{html.escape(str(label))}</span><strong>{html.escape(str(value))}</strong></div>'
        for label,value in items) + '</div>'


def sales_summary(trend):
    total = sum(row["Test revenue (INR)"] for row in trend)
    best = max(trend, key=lambda row: row["Test revenue (INR)"], default=None)
    best_day = date.fromisoformat(best["Date"]).strftime("%d %b") if best and best["Test revenue (INR)"] > 0 else "—"
    return _summary((("7-day test revenue",f"₹{total:,.2f}"),
                     ("Daily average",f"₹{total/len(trend):,.2f}" if trend else "—"),
                     ("Highest sales day",best_day)))


def sales_chart(trend):
    rows=[{"day":date.fromisoformat(row["Date"]).strftime("%d %b"),
           "Date":row["Date"],"Revenue":row["Test revenue (INR)"],
           "latest":index==len(trend)-1} for index,row in enumerate(trend)]
    max_revenue=max((row["Revenue"] for row in rows),default=0)
    return (alt.Chart(alt.Data(values=rows))
            .mark_bar(cornerRadiusTopLeft=6,cornerRadiusTopRight=6,size=28)
            .encode(x=alt.X("day:N",sort=[row["day"] for row in rows],title=None,
                            axis=alt.Axis(labelAngle=0,labelColor="#E7EEF6",labelFontSize=11,domainColor="#53718B",tickColor="#53718B")),
                    y=alt.Y("Revenue:Q",title="Test revenue (INR)",scale=alt.Scale(domain=[0,max(1,max_revenue*1.12)]),
                            axis=alt.Axis(labelColor="#E7EEF6",titleColor="#E7EEF6",gridColor="#35516A",format=",.0f")),
                    color=alt.condition("datum.latest",alt.value("#F4C873"),alt.value("#2AC7AD")),
                    tooltip=[alt.Tooltip("Date:N"),alt.Tooltip("Revenue:Q",title="Test revenue (INR)",format=",.2f")])
            .properties(height=260)
            .configure(background="#091F35",font="sans-serif")
            .configure_view(strokeOpacity=0))


def stock_summary(low):
    empty=sum(row["stock"] <= 0 for row in low)
    return _summary((("Out of stock",empty),("Low stock",len(low)-empty),("Items needing attention",len(low))))


def stock_row(item):
    qty=int(item["stock"])
    critical=qty<=0
    name=html.escape(str(item["name"]))
    label="OUT OF STOCK" if critical else "LOW STOCK"
    return (f'<div class="sd-stock-row{" critical" if critical else ""}">'
            f'<div><div class="sd-stock-state"><span class="sd-alert-dot" aria-hidden="true"></span>{label}</div>'
            f'<div class="sd-stock-item">{name}</div></div><div class="sd-stock-count"><strong>{qty}</strong> portions</div></div>')
