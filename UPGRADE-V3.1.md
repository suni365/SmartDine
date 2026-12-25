# SmartDine V3.1 — AI Copilot (development preview)

## Safely test without an API key
Deploy this branch separately from main and V3.0. Leave the database URL absent
and use only synthetic/demo information. Streamlit Secrets can contain:
```toml
APP_URL = "https://YOUR-NEW-TEST-APP.streamlit.app"
PAYMENT_MODE = "simulation"
SMARTDINE_PLAN = "AI_PRO"
AI_API_ENABLED = "false"
```
Sign in using the public demo owner / owner-demo credentials. Select **AI
Copilot → Data explorer**. Submit test orders and confirm collection in Billing;
explore payment methods, sales by date, popular dishes, stock and audit activity.
Zero activity correctly produces zero totals or no observations. Public demo
credentials and SQLite storage are not suitable for real business data or paid AI.

## Enable genuine conversational AI (private staging only)
Create a new private Supabase database/project, not the existing production
database. Configure the database URL, unique initial owner password (16+
characters), HTTPS app URL, restaurant ID/name, and simulation mode from
.streamlit/secrets.example.toml. Do not share credentials or commit secrets.
Use a restricted-access staging deployment. Create an OpenAI API key in a
separate API project with appropriate spending controls, then set:
```toml
SMARTDINE_PLAN = "AI_PRO"
AI_API_ENABLED = "true"
AI_MODEL = "gpt-5.4-mini"
AI_DAILY_LIMIT = 30
AI_MONTHLY_LIMIT = 500
OPENAI_API_KEY = "YOUR_PRIVATE_KEY"
```
The app requires a database URL, explicit opt-in and key before conversation
is available. The API is paid separately from ChatGPT subscriptions. Model
availability and billing depend on the API account. Do not connect real customer
data before privacy, security, deployment, and payment-gateway review.
Ask questions normally, for example: "What was my revenue yesterday?",
"Show the top five dishes this week", "Compare cash and GPay this month",
"Which stock is below five portions?", "How long did orders take to reach
Ready?" or "Who changed a price today?" Exact local evidence follows the
AI explanation. The AI can request up to three validated aggregate queries
per question; it cannot run SQL, change data, or see another restaurant.
The model sees the question and bounded aggregates; audit and ticket labels
are kept local. Do not type personal details, customer data or secrets.
Voice playback uses browser speech synthesis on demand; browser and language
support varies. No microphone or paid speech API is used.

## Product plans and controls
Set SMARTDINE_PLAN to PRO to remove the AI Copilot workspace and reject AI
queries server-side. Set AI_PRO to allow permitted roles. Subscription settings
are deployment-admin-controlled, not editable by restaurant staff; this is
not yet an automated subscription billing system. Owners receive AI permission
on migration. Other roles need both AI permission and the relevant dataset
permission. Default quotas: 30 questions per India business date, 500 per
calendar month, per restaurant; failed attempts consume a reserved question
and each question has at most two model requests. Usage counts and returned
token counts are stored without prompts or answers; audit records identify
the employee initiating a question. API spending depends on model/token usage,
not just the question limit.

## Scope and limitations
All collection data remains simulated. Revenue excludes unpaid/cancelled
orders, includes dine-in and takeaway, and is not net profit. Collections
use the recorded method ledger and legacy fallback. Historical inventory
snapshots and ingredient/cost data are not recorded; the model should explain
unsupported questions. Analytics date range is bounded to 366 days and query
input to 50,000 rows. Charts and exact totals are computed by the application,
not generated as invented model values. The AI explanation can be wrong;
verify the evidence. Follow-up questions use the immediately preceding query
context, without sending prior filter values. Browser speech is not a
guarantee of Malayalam support. Private database and live-model testing are
required before production deployment.
