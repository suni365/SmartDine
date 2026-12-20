"""Warm antique-gold theme layered over existing functional components."""

def gold_theme_styles():
    return """<style>
:root{--sd-service-heading:linear-gradient(110deg,#314b29,#17604b);--sd-service-heading-border:#efd18f;}
/* Warm gold canvas, with cream native controls for readable contrast.
   Preserve the photographic login background and functional status hues. */
.stApp:not(:has(.st-key-sd_staff_login)) {
  background:radial-gradient(ellipse at 30% 13%,#fff4c6a8 0%,transparent 47%),linear-gradient(130deg,#b48a36 0%,#e8cc83 25%,#f9e7ac 46%,#d5ad5b 64%,#b8903f 100%);
  background-attachment:fixed;color:#302411;
}
.stApp:not(:has(.st-key-sd_staff_login)) [data-testid="stHeader"]{background:#d3b26b;}
body [data-testid="stSidebar"]{background:linear-gradient(165deg,#314b29,#17604b);color:#fff7df;}
body [data-testid="stSidebar"] button{background:#17604b;border-color:#e2be77;color:#fff;}
body [data-testid="stSidebar"] button:hover{background:#0f7058;color:#fff;}
body .hero{background:var(--sd-service-heading);border:1px solid #c79a4b;box-shadow:0 7px 21px #3c28132e;}
body .hero .brand{color:#ffe4a1;}
body .hero p{color:#fff1d3;}
body .st-key-sd_performance,body .st-key-sd_feature_shortcuts,body .st-key-sd_sales,body .st-key-sd_stock,body .st-key-sd_order_activity {
  background:var(--sd-service-heading);
  border-color:#f2cb7b;box-shadow:0 10px 27px #4b351830;
}
body .sd-performance-header,body .sd-analytics-heading,body .sd-order-header{
  background:var(--sd-service-heading);border:1px solid var(--sd-service-heading-border);
  border-radius:14px;padding:clamp(.85rem,2.4vw,1.35rem);
}
body .sd-performance-header h1,body .sd-analytics-heading h2,body .sd-order-header h2,
body .sd-workspace-hero h1,body .sd-workspace-section h2{color:#fff;}
body .sd-workspace-section p{color:#fff3d7;}
body .sd-performance-brand span,body .sd-workspace-brand span{color:#ffe2a0;}
body .sd-performance-meta,body .sd-analytics-title p,body .sd-order-header p{color:#fff1d4;}
/* Non-status metrics use a coordinated brown, green and jewel palette. */
body .sd-perf-blue {background:linear-gradient(135deg,#79462c,#56331e);}
body .sd-perf-sapphire {background:linear-gradient(135deg,#75803d,#485622);}
body .sd-perf-gold {background:linear-gradient(135deg,#9b6d22,#735117);}
body .sd-perf-ocean {background:linear-gradient(135deg,#79516b,#53364d);}
body .sd-perf-emerald,body .sd-perf-teal {background:linear-gradient(135deg,#087969,#055643);}
body .sd-analytics-chip,body .sd-order-mini{background:#60401f;border-color:#b68d51;}
body .sd-analytics-chip span,body .sd-order-mini span{color:#fff5dd;}
body .sd-order-mini{border-top-color:var(--state);}
body .sd-activity-card{background:linear-gradient(145deg,#74502c,#4c331c);border-color:#b68d51;border-left-color:var(--state);}
body .sd-activity-items li,body .sd-activity-ref,body .sd-activity-footer span{color:#fff2d8;}
body .sd-activity-items li{border-color:#b28d5e70;}
body .sd-workspace-hero{background:var(--sd-service-heading);border-color:#efd18f;}
body .sd-workspace-copy p{color:#fff3d7;}
body .sd-workspace-section{background:var(--sd-service-heading);border:1px solid var(--sd-service-heading-border);border-left:4px solid #ffe3a0;border-radius:10px;color:#fff;padding:.8rem 1rem;margin:.2rem 0 .5rem;}
body .sd-workspace-section h2{font-size:clamp(1.15rem,2.5vw,1.55rem);font-weight:800;margin:0;padding:0;color:#fff;}
body .sd-stock-overview div{background:#69491f;border-color:#e4bd72;}
body .sd-stock-overview span{color:#fff5dc;}
body .sd-stock-table th,body .sd-report th{background:#17604b!important;color:#fff!important;}
body .sd-stock-table td,body .sd-report td{background:#fffaf0;color:#3a2a14!important;}
body .sd-stock-table tr:nth-child(even) td,body .sd-report tr:nth-child(even) td{background:#f7edd6;}
body .sd-report td.sd-table-name{color:#fff!important;}
body .sd-receipt,body .sd-receipt-row{background:#fff5de;color:#3c2d16;border-color:#deca9e;}
body .sd-order-head{background:#17604b;}
body [data-testid="stDownloadButton"] button{background:#794d20!important;border-color:#794d20!important;color:#fff!important;}
body [data-testid="stDownloadButton"] button:hover{background:#5c3818!important;}
body .st-key-sd_branding_form{background:#fff9e9;border:1px solid #ac853e;border-radius:16px;padding:1rem;box-shadow:0 5px 14px #523b1620;}
/* All six workspace heroes use the same Service Bell token above. */
.sd-assistance-summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.6rem;}
.sd-assistance-summary div{padding:.7rem .85rem;border-radius:10px;color:#fff;background:#704a24;border:1px solid #e2bf7b;}
.sd-assistance-summary div:nth-child(2){background:#962d32;}
.sd-assistance-summary div:nth-child(3){background:#086348;}
.sd-assistance-summary span{display:block;font-size:.9rem;color:#fff;}
.sd-assistance-summary strong{display:block;font-size:1.65rem;color:#fff;}
@media(max-width:600px){.sd-assistance-summary{grid-template-columns:1fr;}}

.st-key-sd_dining_onboarding{background:#fff9e9;border:1px solid #b08e45;border-radius:18px;padding:clamp(1rem,4vw,1.6rem);box-shadow:0 6px 18px #4a351624;max-width:580px;margin-inline:auto;}
.st-key-sd_dining_onboarding [data-testid="stWidgetLabel"] p{font-weight:750;color:#302411;}
.st-key-sd_dining_onboarding [data-testid="stButton"] button[kind="primary"]{background:#17604b!important;border-color:#17604b!important;color:#fff;min-height:48px;font-weight:750;}
.st-key-sd_dining_onboarding [data-testid="stImage"] img{border:1px solid #d7af65;border-radius:12px;max-width:100%;height:auto;}
.st-key-sd_dining_onboarding [data-testid="stButton"] button{min-height:48px;font-weight:750;}
.sd-dining-step{color:#17604b;font-size:.9rem;font-weight:800;margin-bottom:.3rem;}
.sd-dining-family{background:#eff7ec;border:1px solid #91b49a;border-radius:12px;padding:.8rem;color:#214c38;}
</style>"""
