# SmartDine V2.5 — feature freeze candidate

This candidate builds on the stable main commit `cbe0a00f795b1d57a9d19896cf963c323119ef35`.
The reference branch `backup/stable-2026-12-12` preserves the code before these changes.
It does not back up the database. Back up the database separately before releasing.

## What changed

- **Cooking instructions:** Add optional instructions in the cart, either for all portions of a dish or separately for each portion. Notes are held with the checkout snapshot, retained on retries and shown prominently on paid kitchen orders and receipts. Confirm allergies with restaurant staff; notes are not a guarantee.
- **Takeaway:** The Owner's Tables & QR page has one permanent restaurant-specific takeaway QR. Every checkout from it reserves a unique collection code; the customer sees the code after simulated payment. The code does not grant access to private order tracking. The kitchen shows takeaway orders as pickup orders, with Ready for collection / Collected labels. Paid dine-in and takeaway orders are included exactly once in total test revenue and stock adjustments, with separate subtotals, daily activity CSV and billing summary CSV.
- **Service bell:** Customers at a dine-in table can choose a reason and call restaurant staff before or after checkout. Only one open request is allowed per table. Owner Overview, Kitchen, Billing and the dedicated Service bell workspace display open requests. Enable the assistance buzzer and press its Test button; browser sound permissions may require playing once manually. Requests remain visible until acknowledged and resolved. The shared takeaway QR does not offer the bell because it cannot identify a physical table.

## Data and deployment

The four new tables and indexes are created automatically by the existing Store.init schema initializer. Existing restaurant, table, menu, branding, order, stock and payment rows are not deleted or rewritten. Older orders are treated as dine-in and have empty instructions. A takeaway point is created only when the owner opens Tables & QR. It uses an internal table relationship so existing foreign keys remain intact; it is excluded from the ordinary table list.

**Do not deploy directly to a live restaurant yet.** Use a separate staging database and staging deployment (HTTPS APP_URL, unique staff credentials and PAYMENT_MODE=simulation). Check a fresh install and a copy of an existing test database. Real payments are not implemented in this code. The existing test-mode payment flow is intentionally unchanged.

## Verification

Run `python -m unittest discover -s tests -v` after installing requirements. The 20 baseline tests and seven new targeted tests pass using SQLite. Python syntax checks pass. The new tests cover concurrent takeaway QR provisioning, mixed order revenue, stock, retry safety, per-portion notes, receipt generation, legacy migration and the service-request lifecycle.

Staging acceptance checks still required (Streamlit browser, Supabase/PostgreSQL, actual phones and sound):

1. Compare the existing mobile menu, theme, owner dashboard, bold report tables, branding, inventory, stock editor and ordinary table QR codes with the baseline.
2. Scan Table 01, choose two identical dishes, enter two distinct preferences and confirm the cart. Cancel/fail test payment; retry with the same total. Pay successfully; confirm the kitchen receives exactly one order with both preferences. Verify stock decreases only once. Verify edited cart retains preferences after closing an unpaid checkout.
3. On Owner → Tables & QR, download the takeaway QR and scan it with two different phones. Place orders with preferences; each should get a different collection token and private tracking link. In Kitchen, mark each preparing, ready, collected. Verify customer tracking says Ready for collection and Collected.
4. On the selected business date, check owner and billing totals equal the sum of dine-in and takeaway payments, and verify both order types in CSV exports. Unpaid and failed orders must not count.
5. Without paying, call staff from Table 01; repeat from another phone at Table 01 to confirm one open alert. Use a second table to confirm a separate alert. Enable the assistance buzzer, test speaker output, acknowledge and resolve. Confirm customer status, then request assistance again. Verify a paid customer can also request assistance.
6. Repeat previous regression checks including duplicate checkout taps, concurrent orders, stock depletion, date reports and PDF receipts. Test PostgreSQL with a separate database and a restaurant-specific test configuration.

Do not merge/deploy until these checks succeed. If rollback is needed, use the backup branch and the pre-release database backup; reverting code alone retains the new tables and the internal takeaway table relationship, which the old code would not recognize as a takeaway point.
