"""Staff sign-in presentation only; no authentication or storage logic."""
import base64
import html
from pathlib import Path

_BACKGROUND = Path(__file__).resolve().parent / "assets" / "restaurant-login.jpg"


def login_styles():
    # Bundled asset avoids a third-party request on the sign-in screen.
    try:
        photo = base64.b64encode(_BACKGROUND.read_bytes()).decode("ascii")
        background = f', url("data:image/jpeg;base64,{photo}")'
    except OSError:
        background = ""
    return """<style>
.stApp:has(.st-key-sd_staff_login) {
    background: linear-gradient(115deg, #3e2a16a6, #6b4a2170)""" + background + """;
    background-color: #60451c;
    background-size: cover;
    background-position: center;
    background-attachment: fixed;
}
.stApp:has(.st-key-sd_staff_login) [data-testid="stHeader"] {
    background: transparent;
}
.stApp:has(.st-key-sd_staff_login) .block-container {
    max-width: 840px;
    padding: clamp(2.4rem, 5vh, 4rem) 1.2rem 2rem;
}
.st-key-sd_staff_login {
    color: #14233e;
    background: linear-gradient(145deg, #f8fafc, #fff5e3);
    border: 2px solid #d9a64f;
    border-radius: 26px;
    box-shadow: 0 22px 56px #071b3270;
    padding: 0 clamp(1rem, 4vw, 2.4rem) 1.4rem;
    overflow: hidden;
}
.sd-login-header {
    margin: 0 calc(-1 * clamp(1rem, 4vw, 2.4rem));
    padding: 1.6rem 1rem 1.45rem;
    background: radial-gradient(ellipse at top right, #68642d, transparent 65%),
                linear-gradient(115deg, #3c2813, #65451e);
    color: white;
    text-align: center;
    border-bottom: 4px solid #efb453;
}
.sd-login-company {color: #fff; font-size: 1.1rem; font-weight: 750; letter-spacing: .13em;}
.sd-login-header h1 {font-size: clamp(2.25rem, 6vw, 3.8rem); font-weight: 850;
    color: #fff; margin: .15rem 0; padding: 0; line-height: 1.2;}
.sd-login-header h1 span {color: #ffc36a;}
.sd-login-header h2 {font-size: clamp(1.05rem, 3vw, 1.5rem); color: #fff;
    font-weight: 650; margin: 0; padding: 0;}
.sd-login-header p {color: #d9e8ec; font-size: 1rem; margin: .45rem 0 0; overflow-wrap: anywhere;}
.sd-login-logo {width: 58px; height: 58px; object-fit: contain; background: white; border-radius: 12px; margin-bottom: 8px;}
.st-key-sd_staff_login [data-testid="stForm"] {border: none; padding: 0;}
.st-key-sd_staff_login [data-testid="stWidgetLabel"] p {font-weight: 700; color: #14233e;}
.st-key-sd_staff_login [data-testid="stCaptionContainer"] p {color: #34465c;}
.st-key-sd_staff_login [data-baseweb="select"] > div,
.st-key-sd_staff_login [data-baseweb="input"],
.st-key-sd_staff_login [data-baseweb="base-input"] {
    background: #fff; color: #14233e; border-radius: 10px; min-height: 46px;
}
.st-key-sd_staff_login [data-baseweb="select"] svg,
.st-key-sd_staff_login [data-baseweb="input"] svg,
.st-key-sd_staff_login [data-baseweb="input"] input,
.st-key-sd_staff_login [data-baseweb="input"] button {
    color: #14233e;
}
.st-key-sd_staff_login [data-baseweb="input"] button {background: #fff;}
.st-key-sd_staff_login [data-testid="stFormSubmitButton"] button[kind="primary"] {
    background: #06734e; color: #fff; border: 1px solid #06734e;
    border-radius: 12px; min-height: 52px; font-size: 1.15rem; font-weight: 750;
}
.st-key-sd_staff_login [data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
    background: #045a3d; border-color: #045a3d; color: #fff;
}
.st-key-sd_staff_login button:focus-visible,
.st-key-sd_staff_login a:focus-visible {outline: 3px solid #b7791f; outline-offset: 3px;}
.sd-login-features {
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .65rem;
    padding-top: 1rem; border-top: 1px solid #d4d8dc; color: #14233e;
}
.sd-login-feature {text-align: center; font-size: .9rem; font-weight: 650; line-height: 1.4;}
.sd-login-feature span {display: block; font-size: 1.5rem; margin-bottom: .3rem;}
@media (max-width: 600px) {
    .stApp:has(.st-key-sd_staff_login) .block-container {padding: 2.6rem .7rem 1rem;}
    .st-key-sd_staff_login {border-radius: 18px; padding-bottom: 1rem;}
    .sd-login-header {padding: 1.2rem .75rem;}
    .sd-login-features {grid-template-columns: repeat(2, minmax(0, 1fr));}
}
@media (prefers-reduced-motion: reduce) {
    .stApp:has(.st-key-sd_staff_login) {background-attachment: scroll;}
}
</style>"""


def login_header(brand):
    name = html.escape(str(brand["name"]))
    tagline = html.escape(str(brand.get("tagline") or "Operations, insights and service in sync."))
    logo = brand.get("logo_b64")
    logo_html = (f'<img class="sd-login-logo" alt="Restaurant logo" '
                 f'src="data:image/jpeg;base64,{html.escape(logo, quote=True)}">') if logo else ""
    return (
        '<div class="sd-login-header">'
        f'{logo_html}<div class="sd-login-company">AIOLUTION</div>'
        '<h1>Smart<span>Dine</span></h1><h2>Restaurant Command Centre</h2>'
        f'<p><strong>{name}</strong> · {tagline}</p></div>'
    )


def login_features():
    features = (("🍽️", "QR Ordering to Kitchen"), ("📊", "Live Business Dashboard"),
                ("📦", "Stock & Menu Management"), ("💳", "Billing & Payments"))
    tiles = "".join(f'<div class="sd-login-feature"><span aria-hidden="true">{icon}</span>{label}</div>'
                    for icon, label in features)
    return f'<div class="sd-login-features">{tiles}</div>'
