"""Owner overview presentation, independent of authentication and database logic."""
import base64
import html
from pathlib import Path

FEATURE_IMAGE = Path(__file__).resolve().parent / "assets" / "dashboard-features.jpg"

# Text labels are the accessible names; icons are decorative.
FEATURES = (
    ("PDF receipts", "Download customer receipts", "Billing", "receipt"),
    ("Takeaway ordering", "Dedicated QR · Pickup tracking", "Tables & QR", "takeaway"),
    ("Assistance buzzer", "Customer requests · Staff alerts", "Service bell", "bell"),
)


def dashboard_styles():
    try:
        photo = base64.b64encode(FEATURE_IMAGE.read_bytes()).decode("ascii")
        image_rule = f'.sd-feature-photo{{background-image:url("data:image/jpeg;base64,{photo}")}}'
    except OSError:
        image_rule = ""
    return """<style>
.st-key-sd_performance {
  background: radial-gradient(ellipse at 90% 0%, #143f59, transparent 65%), linear-gradient(125deg,#071b32,#0d2b42);
  border: 1px solid #d6ad61; border-radius: 23px; padding: clamp(1rem,3vw,2rem);
  box-shadow: 0 12px 35px #071b3320; color:#fff;
}
.sd-performance-header {border-bottom: 2px solid #d7af65; padding-bottom: .85rem;}
.sd-performance-brand {font-size:clamp(1rem,2vw,1.3rem);font-weight:800;letter-spacing:.045em;color:white;}
.sd-performance-brand span {color:#f4c873;}
.sd-performance-header h1 {font-size:clamp(1.6rem,4vw,2.7rem);font-weight:800;color:#fff;margin:.5rem 0;padding:0;line-height:1.2;}
.sd-performance-header p {color:#e4edf5;font-weight:600;margin:0;overflow-wrap:anywhere;}
.sd-performance-header img {float:right;width:56px;height:56px;object-fit:contain;background:#fff;border-radius:10px;margin-left:10px;}
.st-key-sd_performance [data-testid="stCaptionContainer"] p,
.st-key-sd_performance [data-testid="stWidgetLabel"] p {color:#e4edf5;}
.st-key-sd_performance [data-baseweb="input"] {background:#fff;color:#14233e;border-radius:10px;}
.st-key-sd_performance [data-baseweb="input"] input {color:#14233e;background:#fff;}
.sd-performance-grid {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;}
.sd-performance-tile {display:flex;align-items:center;gap:clamp(.65rem,2vw,1.3rem);min-height:112px;padding:clamp(.9rem,2vw,1.4rem);border:1px solid #ffffff38;border-radius:16px;color:#fff;box-shadow:0 6px 18px #0002;box-sizing:border-box;min-width:0;}
.sd-performance-tile .sd-tile-icon {font-size:clamp(1.55rem,4vw,2.25rem);flex:none;border-right:1px solid #ffffff70;padding-right:clamp(.65rem,2vw,1.2rem);line-height:1.25;}
.sd-performance-tile .sd-tile-content {min-width:0;}
.sd-performance-tile .sd-tile-label {font-size:clamp(.9rem,2vw,1.1rem);font-weight:650;line-height:1.3;color:#fff;}
.sd-performance-tile .sd-tile-value {font-size:clamp(1.35rem,3.1vw,2.45rem);font-weight:850;line-height:1.2;color:#fff;overflow-wrap:anywhere;font-variant-numeric:tabular-nums;margin-top:.35rem;}
.sd-perf-emerald {background:linear-gradient(135deg,#087f79,#04534e);}
.sd-perf-blue {background:linear-gradient(135deg,#235b91,#122d55);}
.sd-perf-sapphire {background:linear-gradient(135deg,#176493,#123d64);}
.sd-perf-gold {background:linear-gradient(135deg,#9b711f,#745018);}
.sd-perf-ocean {background:linear-gradient(135deg,#155b70,#0c364e);}
.sd-perf-teal {background:linear-gradient(135deg,#087c79,#075154);}
.sd-performance-meta {color:#e4edf5;font-size:.96rem;line-height:1.6;border-top:1px solid #d7af6566;padding-top:.7rem;display:flex;gap:1rem;flex-wrap:wrap;}
.st-key-sd_feature_shortcuts {background:linear-gradient(125deg,#071b32,#123b51);border:1px solid #d7af65;border-radius:20px;padding:1rem;}
.st-key-sd_feature_shortcuts h2 {color:#fff;margin:0 0 .5rem;}
.sd-feature-photo {aspect-ratio:4/3;background-color:#20455d;background-size:300% auto;background-repeat:no-repeat;border-radius:12px 12px 0 0;border:1px solid #d7af65;}
.sd-feature-receipt {background-position:0% 50%;}.sd-feature-takeaway {background-position:50% 50%;}.sd-feature-bell {background-position:100% 50%;}
.sd-feature-label {background:#075e59;color:#fff;padding:12px;min-height:88px;border:1px solid #d7af65;border-top:0;border-radius:0 0 12px 12px;}
.sd-feature-label strong {display:block;font-size:1.1rem;color:#fff;}
.sd-feature-label span {display:block;font-size:.92rem;color:#fff;margin-top:.2rem;}
.sd-feature-label.sd-feature-gold {background:#805b17;}
.st-key-sd_feature_shortcuts [data-testid="stButton"] button {background:#f5d28c;color:#12233e;border:1px solid #d7af65;font-weight:750;min-height:44px;}
.st-key-sd_feature_shortcuts [data-testid="stButton"] button:hover {background:#ffdf9e;color:#12233e;}
.st-key-sd_feature_shortcuts button:focus-visible {outline:3px solid white;outline-offset:2px;}
@media(max-width:600px) {
  .sd-performance-grid {grid-template-columns:1fr;gap:9px;}
  .sd-performance-tile {min-height:84px;}
  .st-key-sd_performance {border-radius:15px;}
  .sd-performance-header img {width:44px;height:44px;}
}
</style>""" + "<style>" + image_rule + "</style>"


def performance_header(brand):
    name = html.escape(str(brand["name"]))
    logo = brand.get("logo_b64")
    logo_html = (f'<img alt="Restaurant logo" src="data:image/jpeg;base64,{html.escape(logo, quote=True)}">') if logo else ""
    return (f'<div class="sd-performance-header">{logo_html}'
            '<div class="sd-performance-brand">AIOLUTION <span>SmartDine</span></div>'
            '<h1>Restaurant Performance</h1>'
            f'<p>{name} · Simulated collections</p></div>')


def performance_cards(stats, money):
    """Use existing paid-order statistics; never hardcode demo figures."""
    records = stats["records"]
    dine_in = [o for o in records if o["order_type"] == "DINE_IN"]
    takeaway = [o for o in records if o["order_type"] == "TAKEAWAY"]
    count = stats["orders"]
    dishes = stats["dishes"]
    cards = (
        ("Total test revenue", money(stats["revenue"]), "₹", "emerald"),
        ("Paid orders", count, "🛒", "blue"),
        (f"Dine-in revenue · {len(dine_in)} paid", money(sum(o["total_paise"] for o in dine_in)), "🍽", "sapphire"),
        (f"Takeaway revenue · {len(takeaway)} paid", money(sum(o["total_paise"] for o in takeaway)), "🛍", "gold"),
        ("Average order value", money(round(stats["revenue"]/count)) if count else "—", "▤", "ocean"),
        ("Top dish", max(dishes, key=dishes.get) if dishes else "—", "🍲", "teal"),
    )
    tiles = "".join(
        f'<div class="sd-performance-tile sd-perf-{tone}"><span class="sd-tile-icon" aria-hidden="true">{icon}</span>'
        f'<div class="sd-tile-content"><div class="sd-tile-label">{html.escape(label)}</div>'
        f'<div class="sd-tile-value">{html.escape(str(value))}</div></div></div>'
        for label, value, icon, tone in cards)
    meta = (f'<div class="sd-performance-meta"><span>Guests (estimated): <strong>{stats["customers"]}</strong></span>'
            f'<span>Items ordered: <strong>{stats["items"]}</strong></span>'
            f'<span>Paid visits: <strong>{stats["visits"]}</strong></span></div>')
    return '<div class="sd-performance-grid">' + tiles + '</div>' + meta


def feature_card(title, description, photo):
    gold = " sd-feature-gold" if photo == "takeaway" else ""
    return (f'<div class="sd-feature-photo sd-feature-{photo}" aria-hidden="true"></div>'
            f'<div class="sd-feature-label{gold}"><strong>{html.escape(title)}</strong>'
            f'<span>{html.escape(description)}</span></div>')
