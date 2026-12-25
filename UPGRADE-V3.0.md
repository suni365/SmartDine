# SmartDine V3.0 — restaurant management development preview

**Branch:** dev/v3.0-restaurant-management (based on the Dec 20 V2.6 live status / cancellation / dashboard recovery). Do not merge or deploy to production without approval.

## First run

Use a separate staging Supabase project or the local SQLite demo. Back up the existing database first. Install requirements, then run `streamlit run app.py`. The schema additions create new tables and migrate existing category names without deleting orders, menus, or family sessions. No live Supabase credentials are needed for the SQLite demo.

Existing shared role passwords have been replaced with individual accounts. On the first V3 startup, username `owner` is seeded using `OWNER_PASSWORD`; subsequent restarts do not overwrite its password. Local demo only: `owner / owner-demo`, `kitchen / kitchen-demo`, `billing / billing-demo`. In staging the owner provisions staff under **User & roles**, using unique passwords (minimum 12 characters). Other shared-role secrets are no longer used outside local demo. The app continues to require a secure initial owner secret, HTTPS app URL, and PAYMENT_MODE=simulation on a configured PostgreSQL deployment.

## Features

- Restaurant-scoped staff accounts, activation, password resets, named roles with configurable workspace permissions, server-side permission checks (including stock-only vs. menu pricing), 12-hour revocable sessions and basic sign-in throttling. Owner permissions cannot be changed; at least one active Owner must remain.
- Audit log records committed staff mutations with previous/new values, sign-ins, sign-outs and workspace openings. Password secrets, private tokens and photos themselves are not stored. The application provides no log-editing interface, and database triggers block normal updates/deletes (including PostgreSQL truncate). Database administrators still control the database. Audit retention, privileged tamper resistance and multi-tenant RLS require a production security review.
- Menu categories can be created, renamed, ordered and hidden; existing category names migrate automatically. Dishes support uploaded photos, a dietary label and restaurant recommendation. QR guest menu and takeaway support search, category chips, add/quantity controls and cart review. Owners can configure up to six companion dishes per menu item for rule-based upsells; no external AI service is required. Existing allergy and order tracking remain.
- Cash, GPay, PhonePe, Paytm, other UPI, cards, other online and other payments. Counter staff can allocate a final group or takeaway bill across multiple methods; payment must equal the bill exactly. Existing online payment simulation is tracked separately. Legacy orders without ledger entries are reconciled based on available payment data, never guessed as a specific provider.
- Daily method summary, online subtotal (GPay is included, not added twice), total collections, dine-in/takeaway totals, CSV and reconciliation differences. Paid orders and ledgers are written atomically; prior orders remain intact.

## Important limitations

This branch is a **development demo**, not a live payment gateway or a production-ready financial system. Staff-entered collections and simulation are not bank settlements. No actual funds are transferred or independently verified. Real gateway confirmation, refunds, tax invoices, cash drawer reconciliation, payment provider customization, more granular approval/refund permissions, subcategories/multiple category tags, machine-learned recommendations and production multi-tenant security testing are follow-up work. The menu uses its own SmartDine design rather than copying another app. Test the staging migration and mobile layout with actual restaurant photos and devices before deploying.
