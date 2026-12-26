"""Authenticated AI Copilot UI, local evidence, charts and optional browser speech."""
import json
from time import monotonic
from datetime import date, timedelta
from pathlib import Path
import pandas as pd
import streamlit as st
import altair as alt
from streamlit.components.v1 import html, declare_component
from ai_analytics import DATASETS, NUMERIC_FIELDS
from business_ai import OpenAIProvider
from store import RuleError, today
from voice_input import voice_draft, should_submit_voice

LABELS={"sales":"Sales and revenue","collections":"Payment collections","items":"Dish performance","orders":"Order activity","kitchen":"Kitchen performance","inventory":"Stock snapshot","audit":"Staff audit activity","service":"Service requests","pairings":"Frequently ordered together","reconciliation":"Payment reconciliation"}
def label(s): return s.replace("_"," ").capitalize()
def format_value(value,unit):
    if value is None:return "No observations"
    if unit=="INR":return f"₹{value:,.2f}"
    if unit=="minutes":return f"{value:,.2f} min"
    return f"{value:,.0f}"

def speech(text):
    # Encode as JS string; escape all literal HTML delimiters.
    literal=json.dumps(text,ensure_ascii=True).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    html('''<button id="listen" style="background:#087f70;color:white;border:0;border-radius:9px;padding:10px 18px;font:600 14px system-ui;cursor:pointer">Listen to answer</button>
<button id="stop" style="background:#f5ecd7;color:#172554;border:0;border-radius:9px;padding:10px 14px;font:600 14px system-ui;cursor:pointer">Stop</button>
<span id="msg" style="font:13px system-ui;color:#64748b" role="status"></span>
<script>
const answer='''+literal+''';
const msg=document.getElementById("msg");
const listen=document.getElementById("listen");
if(!("speechSynthesis" in window)){listen.disabled=true;msg.textContent=" Speech unavailable in this browser."}
else {
listen.onclick=()=>{window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(answer);u.rate=0.95;u.lang=/[\u0d00-\u0d7f]/u.test(answer)?"ml-IN":"en-IN";u.onerror=()=>{msg.textContent=" Speech unavailable."};window.speechSynthesis.speak(u)};
document.getElementById("stop").onclick=()=>window.speechSynthesis.cancel();
}
</script>''',height=54)

def result_view(r):
    with st.container(border=True):
        st.subheader(LABELS[r["dataset"]]+" · "+label(r["metric"]))
        st.caption(f'{r["start"]} to {r["end"]} · India business dates')
        a,b=st.columns(2)
        a.metric("Overall result",format_value(r["total"],r["unit"]))
        b.metric("Matching records",r["matched_records"])
        st.caption(r["definition"])
        if r["filters"]: st.caption("Filters: "+" · ".join(f'{label(f["field"])} {f["op"]} {f["value"]}' for f in r["filters"]))
        if r["groups_total"]>len(r["rows"]):st.caption(f'Showing {len(r["rows"])} of {r["groups_total"]} groups; overall result covers all matching records.')
        if r["rows"]:
            df=pd.DataFrame(r["rows"]).rename(columns={"label":"Group","value":"Value","observations":"Records"})
            plot=df.dropna(subset=["Value"])
            if r["dimension"]!="total" and r["chart"]!="table" and not plot.empty:
                is_date=r["dimension"]=="day"
                line=is_date and r["chart"] in ("auto","line")
                base=alt.Chart(plot).encode(x=alt.X("Group:T" if line else "Group:N",title=label(r["dimension"]),sort=None if line else "-y"),y=alt.Y("Value:Q",title=label(r["metric"])+" ("+r["unit"]+")"),tooltip=["Group","Value","Records"])
                chart=base.mark_line(point=True,color="#087f70") if line else base.mark_bar(color="#087f70",cornerRadiusTopLeft=4,cornerRadiusTopRight=4)
                st.altair_chart(chart,use_container_width=True)
            else:
                if r["matched_records"]==0:st.info("No recorded data matches this request.")
            df["Value"]=df["Value"].map(lambda v:format_value(None if pd.isna(v) else v,r["unit"]))
            st.dataframe(df,hide_index=True,use_container_width=True)
        else:st.info("No matching groups were recorded.")
        if r.get("local_details"):
            st.caption("Exact recorded changes (most recent 30); displayed locally only.")
            st.dataframe(pd.DataFrame(r["local_details"]),hide_index=True,use_container_width=True)

def explorer(store,rid,session,allowed):
    if not allowed:
        st.info("No analytics datasets are assigned to your role.");return
    st.caption("Choose live data, a metric and grouping. This works without an AI API key.")
    d=st.selectbox("Dataset",list(allowed),format_func=lambda x:LABELS[x],key="ai_dataset")
    m=DATASETS[d]
    a,b=st.columns(2)
    metric=a.selectbox("Measure",list(m["metrics"]),format_func=label,key="ai_metric_"+d)
    dimension=b.selectbox("Group by",m["dimensions"],format_func=label,key="ai_dim_"+d)
    current=date.fromisoformat(today())
    if d=="inventory":start=end=current
    else:
        a,b=st.columns(2)
        start=a.date_input("From",current-timedelta(days=6),max_value=current,key="ai_from")
        end=b.date_input("To",current,max_value=current,key="ai_to")
    filter_field=st.selectbox("Optional filter",["None",*m["filters"]],format_func=label,key="ai_filter_"+d)
    filters=[]
    if filter_field!="None":
        a,b=st.columns(2)
        op=a.selectbox("Match",["equals","gte","lte"] if filter_field in NUMERIC_FIELDS else ["equals","contains"],key="ai_op_"+filter_field)
        value=b.text_input("Filter value",max_chars=100,key="ai_value_"+filter_field)
        if value.strip():filters=[{"field":filter_field,"op":op,"value":value}]
    a,b=st.columns(2)
    sort=a.selectbox("Sort",["highest","lowest","chronological"],key="ai_sort")
    chart=b.selectbox("Chart",["auto","bar","line","table"],key="ai_chart")
    q={"dataset":d,"metric":metric,"dimension":dimension,"start":start.isoformat(),"end":end.isoformat(),"filters":filters,"sort":sort,"limit":30,"chart":chart}
    if st.button("Analyse live data",type="primary",key="ai_explore"):
        try:
            results=store.explore(rid,session,[q])
            st.session_state.ai_evidence={"queries":[q],"results":results}
        except RuleError as exc: st.warning(str(exc))
        except Exception: st.error("Could not retrieve analytics. Please try again.")
    evidence=st.session_state.get("ai_evidence")
    if evidence:
        try:
            store.verify_results(rid,session,evidence["queries"])
            for result in evidence["results"]:result_view(result)
        except RuleError:st.session_state.pop("ai_evidence",None)

def copilot_ui(store,rid,session,api_enabled,key,model):
    try: info=store.ai_info(rid,session)
    except RuleError as exc: st.warning(str(exc));return
    if st.session_state.get("ai_scope")!=(rid,session):
        for k in ("ai_chat","ai_evidence","ai_question","ai_voice_event","ai_consent","ai_voice_conversation","ai_voice_done_id","ai_voice_reply_id","ai_notice","ai_elapsed"):st.session_state.pop(k,None)
        st.session_state.ai_voice_generation=st.session_state.get("ai_voice_generation",0)+1
        st.session_state.ai_scope=(rid,session)
    st.title("✦ SmartDine AI Copilot")
    st.caption("AI Pro · Your restaurant's business intelligence")
    a,b,c=st.columns(3)
    a.metric("Subscription","AI Pro")
    b.metric("Questions today",f'{info["used_today"]} / {info["daily_limit"]}')
    c.metric("Questions this month",f'{info["used_month"]} / {info["monthly_limit"]}')
    st.caption("Usage resets by Indian business date and calendar month. Each question uses at most two model requests.")
    allowed=[d for d,m in DATASETS.items() if set(m["permissions"]).intersection(info["permissions"])]
    live=bool(store.url and api_enabled and key)
    if live:
        st.success("AI conversation enabled · read-only analytics")
        st.caption("Your question and limited aggregated data are sent to the configured AI provider. Avoid personal data, passwords and customer information. All payment amounts are test records, not bank settlements.")
    else:
        st.info("Live AI conversation is not enabled. Explore actual stored demo data below; no model calls or API charges occur. Paid AI requires a private staging database, an API key and explicit enablement.")
    chat, data=st.tabs(["Ask SmartDine","Data explorer"])
    with chat:
        st.markdown("**Try asking**")
        st.markdown("- What was yesterday's revenue? Compare cash, GPay and other payments.\n- Which dishes sold the most this week? Show a chart.\n- What stock needs attention? Which staff activity was recorded today?")
        if live and allowed:
            consent=st.checkbox("I understand that questions and limited aggregate data go to the AI provider.",key="ai_consent")
            conversation=st.checkbox("Voice conversation · automatically ask and speak",key="ai_voice_conversation",disabled=not consent)
            conversation=bool(consent and conversation)
            st.caption("Speaking in conversation mode submits one question and uses your AI allowance. Turn it off to review the draft first. Your browser's speech service may process microphone audio or playback remotely; avoid personal information.")
            # Verify the previous answer before passing it to any browser component.
            checked_response=st.session_state.get("ai_chat")
            if checked_response:
                try: store.verify_results(rid,session,checked_response["queries"])
                except RuleError:
                    st.session_state.pop("ai_chat",None)
                    st.session_state.pop("ai_voice_reply_id",None)
                    checked_response=None
            reply=None
            if conversation and checked_response and st.session_state.get("ai_voice_reply_id"):
                reply={"id":st.session_state.ai_voice_reply_id,"text":checked_response["answer"]}
            voice_submit=False
            spoken_question=None
            try:
                voice_component=declare_component("smartdine_voice_question",path=str(Path(__file__).with_name("voice_capture")))
                event=voice_component(enabled=consent,conversation=conversation,reply=reply,
                        done_id=st.session_state.get("ai_voice_done_id"),
                        key="ai_voice_capture_"+str(st.session_state.get("ai_voice_generation",0)),default=None)
                draft=voice_draft(event,st.session_state.get("ai_voice_event"))
                if draft:
                    # Consume before calling AI, even when consent has been withdrawn.
                    st.session_state.ai_voice_event=draft[0]
                    if consent:
                        st.session_state.ai_question=draft[1]
                        voice_submit=should_submit_voice(event,draft,consent,conversation)
                        if voice_submit: spoken_question=draft[1]
            except Exception:
                st.caption("Voice input is unavailable on this deployment. You can still type your question.")
            with st.form("ai_ask_form"):
                q=st.text_area("Ask in your own words",placeholder="Compare this week's sales by payment method",max_chars=600,key="ai_question")
                submit=st.form_submit_button("Ask SmartDine",type="primary",disabled=not consent)
            if consent and (submit or voice_submit):
                previous=st.session_state.get("ai_chat",{}).get("queries",[])
                st.session_state.pop("ai_notice",None)
                st.session_state.pop("ai_voice_reply_id",None)
                started=monotonic()
                status=st.empty()
                stages={"planning":"Understanding your question…","retrieving":"Reading live restaurant data…","answering":"Preparing your answer…"}
                def show_progress(stage):
                    status.info(stages[stage])
                try:
                    status.info("Checking your AI allowance…")
                    provider=OpenAIProvider(key,model)
                    st.session_state.ai_chat=store.ask(rid,session,spoken_question if voice_submit else q,provider,previous,on_progress=show_progress)
                    st.session_state.ai_elapsed=monotonic()-started
                    if voice_submit: st.session_state.ai_voice_reply_id=st.session_state.ai_voice_event
                except RuleError as exc:st.session_state.ai_notice=str(exc)
                except Exception:st.session_state.ai_notice="AI is unavailable. Check the configured API service and model."
                finally:
                    status.empty()
                if voice_submit:
                    st.session_state.ai_voice_done_id=st.session_state.ai_voice_event
                    st.rerun()  # Send the completed answer to the same voice component; event already consumed.
            if st.session_state.get("ai_notice"):st.warning(st.session_state.ai_notice)
            response=st.session_state.get("ai_chat")
            if response:
                try:
                    if response is not checked_response: store.verify_results(rid,session,response["queries"])
                    st.markdown("**Previous AI interpretation**" if st.session_state.get("ai_notice") else "**AI interpretation**")
                    st.text(response["answer"])
                    if st.session_state.get("ai_elapsed") is not None:
                        st.caption(f'Analysis and answer: {st.session_state.ai_elapsed:.1f} seconds')
                    speech(response["answer"])
                    st.caption("Playback uses your browser or device speech service; availability varies by device and language.")
                    st.caption("Check the exact evidence below; AI explanations can contain mistakes.")
                    for result in response["results"]:result_view(result)
                except RuleError:
                    st.session_state.pop("ai_chat",None)
                    st.session_state.pop("ai_voice_reply_id",None)
                if st.button("Clear conversation",key="ai_clear"):
                    for k in ("ai_chat","ai_voice_reply_id","ai_notice","ai_elapsed"):st.session_state.pop(k,None)
                    st.rerun()
        elif live:st.info("Your role has no analytics datasets assigned.")
        else:st.caption("Natural-language questions will be available when the secure AI integration is enabled. Use Data explorer to test live charts now.")
    with data:explorer(store,rid,session,allowed)
