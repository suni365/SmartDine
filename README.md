# AIOLUTION Smart Dine V2
Created by Sunita Kumari Panicker | Restaurant ordering MVP

A responsive Streamlit application with an SQLite local demonstration and optional
persistent Supabase PostgreSQL storage. No Oracle VM or AI API is required.

## Important: test-only payments
The checkout is a **Razorpay-style simulation**, not an actual Razorpay integration.
Success and failure buttons simulate the provider outcome. No card data is requested;
no money moves. Revenue and receipts are explicitly marked test data. Failed/pending
orders do not appear in the kitchen. This version is not ready for live restaurant
payments or tax invoices. A real Razorpay test integration would need server-side
order creation, signature verification, captured payment verification, webhook
verification, idempotency, and a reservation/refund policy. Do not simply swap in
live keys or trust a browser success event.

## 1. Run a local demo on Windows
1. Extract the ZIP to a new folder. Open PowerShell in the extracted project folder.
2. Run:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe -m streamlit run app.py
   ```
3. Browse http://localhost:8501. No secrets required for the demo.
4. Staff login: Owner / `owner-demo`; Kitchen / `kitchen-demo`; Billing /
   `billing-demo`. These are intentionally public demo credentials and NOT for
   internet-facing use. Six sample tables and eight dishes are automatically created.
5. Open Owner → Tables & QR → Open customer menu. For local testing use another
   browser tab. A localhost QR cannot be scanned from a phone to reach the PC.
   For mobile testing, deploy the cloud version (below).

## 2. Save the source first (GitHub)
- Create a NEW private repository called AIOLUTION-SmartDine-V2 at https://github.com/new.
- Extract the archive; commit/upload the project contents, including the hidden
  .streamlit/config.toml, .streamlit/secrets.example.toml and .gitignore.
- Never upload .streamlit/secrets.toml, .env, database files, actual database URLs,
  staff passwords or API keys. Do not upload a database from the demo.
- If using Git CLI from the extracted folder:
  ```bash
  git init
  git add .
  git commit -m "Smart Dine V2 initial MVP"
  git branch -M main
  git remote add origin <YOUR_PRIVATE_REPOSITORY_URL>
  git push -u origin main
  ```
  Create an empty repository if using these commands.

## 3. Persistent Supabase database
- Create a dedicated test project at https://supabase.com/dashboard on an eligible
  free plan. Use a strong unique database password and save it privately.
- From the project's Connect dialog copy the PostgreSQL **Session pooler** URI
  (port 5432, IPv4-compatible). Substitute the correct URL-encoded database
  password and append `?sslmode=require` (or &sslmode=require if a query already exists).
- The app creates the `smart_dine` schema and tables automatically at first startup.
  Do not expose this schema via Supabase's public Data API; it is server-side only.
  Alternatively, in the SQL editor run `CREATE SCHEMA IF NOT EXISTS smart_dine;`
  then `SET search_path TO smart_dine;` then the entire schema.sql in one transaction.
- For a local PostgreSQL test copy .streamlit/secrets.example.toml to
  .streamlit/secrets.toml and set actual values.
- Supabase storage persists independently from the Streamlit process.
  A dedicated least-privileged database role and managed backups should be used
  before any production deployment.

## 4. Deploy to Streamlit Community Cloud
1. Go to https://share.streamlit.io and connect the GitHub account with permission
   for the private repo.
2. Create app, select the repository, main branch, app.py, and choose a subdomain.
3. In Advanced settings → Secrets paste a copy of .streamlit/secrets.example.toml,
   replacing EVERY placeholder. Use three different staff passwords of at least
   16 characters. APP_URL must be the final HTTPS app address.
4. Set PAYMENT_MODE="simulation". SEED_DEMO_DATA="true" creates a sample menu
   and tables on first initialization; false creates an empty restaurant.
5. Deploy then open Owner dashboard and generate table QR codes. Share the
   customer QR links only with intended test participants; staff passwords
   must not be given to customers. Ensure the application is visible to test
   customers (app visibility is distinct from repository visibility).
6. Scan a printed QR from a phone. The customer menu should open without a staff login.
7. If deployment fails, check the dependency install and app log, but do not
   send log excerpts containing secrets or connection strings.

Official references:
- https://docs.streamlit.io/deploy/streamlit-community-cloud/get-started/connect-your-github-account
- https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management
- https://supabase.com/docs/guides/database/connecting-to-postgres
- https://docs.streamlit.io/develop/api-reference/execution-flow/st.fragment

Free plans have resource, availability, visibility and inactivity limits, which
must be checked in the user's accounts. Community Cloud is for MVP testing, not
an uptime guarantee. Do not upgrade plans automatically.

## 5. Test the full restaurant workflow
Use different browser sessions for staff and customer (incognito or different devices).
- Owner: create a table and QR, add dishes and stock.
- Customer: scan QR, enter party size, choose dishes, continue to test payment.
- Simulate failure: status shows failed and kitchen contains no order; stock unchanged.
- Simulate success: a NEW order appears in kitchen, stock decreases once, receipt and
  daily report show test payment. A repeated click cannot charge/decrement twice.
- Kitchen: Start preparing → Mark ready → Mark served. Customer status and owner
  reports update automatically within roughly five seconds during active sessions.
- Stock: exhaust a dish; it disappears from menu. Owner can add portions with a positive
  stock adjustment. Payment refuses if stock changed before confirmation.
- Billing: view paid orders by India business date, download individual test receipts and export table-wise daily collections as CSV.
- Owner: daily simulated revenue, paid orders, guest counts, quantity of ordered dishes,
  popular dishes, order statuses and low-stock alerts.
- Guest counts are declared party sizes once per browser visit per day, not a
  verified count of physical visitors. Multiple devices or restarted sessions may
  count the same party more than once. Click “Start a new dining visit” for a new party.
- Copy/bookmark the private order tracking link if closing the browser; tokens are
  bearer secrets, so do not share them publicly.

## 6. Automated tests
From the project folder:
```bash
python -m unittest discover -s tests -v
```
Eight tests exercise SQLite workflow, failure gating, duplicate payment, stock
contention, rollback, price snapshots, status transitions, tenant-scoped operations,
visit counting, restart persistence and restocking.

## 7. Architecture and current limitations
- app.py: mobile customer menu, payment simulation, tracking, role-scoped staff
  views, analytics, inventory and QR generation.
- store.py: transactions, server-derived price totals, stock checks, state machine,
  scoped queries, SQLite and PostgreSQL adapter.
- schema.sql: persistent relational data structure.
- Shared sample data is for one configured restaurant per deployment; design scopes
  staff queries by restaurant_id and customer menu by QR token. There is no
  self-service multi-restaurant onboarding, per-staff account directory, full
  audit logging, password recovery, rate limiting or production identity provider.
- Updates are polling-based, not websocket push. Browser session visits can reset.
- Stock is tracked in sellable portions, not individual ingredients or recipes.
- Bills are per order, with a table-wise collection summary, not consolidated open table accounts; no taxes/discounts/refunds
  or GST invoice automation in this MVP. Multiple orders remain linked to each
  table and guest visit. Live payment integration needs separate implementation.
- Prices in receipts are integer paise, stored as snapshots at checkout.
- Stock is checked at checkout and committed only at successful simulated payment;
  a pending order does not reserve stock.
- Database logic tested locally with SQLite. Actual Streamlit browser execution,
  PostgreSQL connectivity, mobile layout and hosted concurrency still require
  integration testing in the user's deployment environment.


## Development branch: shared-table dining groups
This branch is a development demo, not the deployed production application. It
uses a separate SQLite file `smart_dine_v2_demo.db` by default, and ignores
`DATABASE_URL`; only an explicitly configured test database at
`SMARTDINE_V2_DEV_DATABASE_URL` can be used. Never point it at production.
Run locally:
```
python -m pip install -r requirements.txt
python -m unittest -v test_dining.py
python -m streamlit run app.py --server.port 8502
```
Sign in as Owner with `owner-demo`, open Tables & QR, save the table's actual
seat capacity, then open its QR menu on two separate browser sessions.
Create a group, copy the private join code to a family member's session, and
create a second independent group from another session at the same table.
Submit orders; use Kitchen (`kitchen-demo`) to acknowledge any allergy note
and advance orders to Served. Return to the customer screen and refresh;
request a cash bill or simulate online payment. Billing (`billing-demo`) can
confirm cash and clear seats once guests leave. The owner revenue report only
includes paid orders. No real money is collected. Takeaway maintains its
existing simulated advance-payment path. Customer status is refreshed manually.
This is a simplified dining-group menu, not a complete mobile UX regression
test; browser testing, PostgreSQL integration testing, tax invoicing, real
payment integration, and restaurant operational/security validation remain
necessary. No allergen-free preparation is guaranteed.

### Verify the V2.6 live-status, cancellation and owner reconciliation changes

Use an isolated demo database or a dedicated staging Supabase project. Do not
test cancellations or payment simulations against production orders.

1. Join one family from two phone sessions; submit three distinct tickets. In
   Kitchen advance one ticket through New, Preparing, Ready and Served. The
   customer's bottom Live order status panel should refresh within roughly
   five seconds while the tab is active; its last-checked time should change.
2. Cancel a separate, still-unacknowledged New ticket on one phone. Confirm the
   ticket is marked cancelled, stock is restored once, the group subtotal drops
   by precisely the ticket amount, and the other phone and kitchen agree.
   Acknowledged, preparing, served or paid tickets cannot be customer-cancelled.
3. In Overview and Billing, check collected (selected date), outstanding (all
   live open groups), and cancelled (selected date, excluded from both amounts).
   Outstanding records include item names, quantities, kitchen state and bill
   state even before payment. Cancelled tickets remain visible as audit history.
4. Serve the remaining tickets, request the group bill, and confirm demo cash
   payment. The outstanding amount becomes zero, collected revenue increases
   once by the remaining group total, and cancelled orders are not charged.
   Repeating the confirmation must not duplicate revenue.
5. Test the service bell with an actual audible staff browser and speakers,
   allow autoplay if requested, and acknowledge the request to stop the alarm.

Automated tests: `python -m unittest discover -s tests -v` and
`python -m unittest test_dining -v`. Local tests use isolated SQLite; the real
mobile browser timer, audible playback, and Supabase connectivity still need
staging verification.
