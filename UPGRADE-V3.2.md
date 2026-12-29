# SmartDine V3.2 — Performance, Security & Stability (development)

## Scope
Built atop the reviewed V3.1 voice branch and the supplied SmartDine V3.1 fixed archive.
The branch is a development candidate, not a production release.

### Stability and security carried forward
- Targeted order audit snapshots, serialization/deadlock retry for protected staff operations, owner recovery code, per-source sign-in throttling.
- Staff cancellation with explicit reason and restock choice; paid orders cannot be cancelled through that workflow.
- Cooking instruction preservation on group orders and payment-cancel UI behavior.
- Default Streamlit security protections are no longer disabled in the dev container launch command.

### Performance changes
- Menu stock and price metadata stays live. The guest UI displays up to 12 filtered dishes per page and retrieves only uploaded photos for that page. Cart and recommendation calculations still use the full authorized menu.
- Menu management loads only the selected item's photo. Stock-only screens do not load photos. Customer display thumbnails are bounded to 480×360 with a bounded in-process cache; stored photos are unchanged.
- Audit views use 50-record, server-filtered pages with explicit larger CSV export. Existing records and append-only behavior remain; existing item/stock audit snapshots target the edited item.
- Kitchen, group and dashboard item detail reads batch order IDs in groups of up to 100, including per-portion cooking notes. Billing filters old closed sessions in SQL.
- Additive indexes support restaurant-scoped menu, order, billing and audit reads.

### Verification
Local SQLite: 66 existing discovered tests passed (including the six new fixes tests); four root dining tests and four new performance/security tests passed. The Node voice capture mock-browser test passed. Eleven Streamlit-dependent test modules could not import because Streamlit was unavailable in the review environment. Live PostgreSQL concurrency test was skipped (no disposable database). No API requests were made. For 20 kitchen tickets, the added regression verifies two item/instruction SQL reads rather than two per ticket. This is a query-count improvement, not an end-to-end latency measurement.

### Before staging or production
- Use a separate disposable Supabase/PostgreSQL database, HTTPS app URL, and unique staff/recovery credentials. Do not use real client data. Never commit secrets.
- Keep AI_API_ENABLED false during ordinary UI, performance, and security tests. Verify the AI request limits before enabling live API calls.
- Run full Streamlit UI tests, PostgreSQL concurrency tests, validate startup migration and measure realistic peak-hour performance. Validate menu paging, photo replacement, audit filters/export, dashboard and billing totals, customer status updates, and cancellation across two clients.
- Real payment processing, MFA, stricter session controls, database-level tenant isolation and full security monitoring require additional implementation and review. Payment flow remains simulated.
- Do not merge or deploy to the existing app before approval.
