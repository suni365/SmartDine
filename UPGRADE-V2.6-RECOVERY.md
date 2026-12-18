# SmartDine V2.6 recovery — staging candidate only

Base: main 365f3c445834d8ee38e4d5e445978ce7bab44ee7.
Earlier reference: V2.5.1 51803d80931766f7c1350ed0e67d6cb7088beb6d.
No deployment, live database access or real payment integration is part of this recovery.

## Changes
- Dine-in groups use the existing photo renderer and colour palette, reactive quantities,
  per-portion preferences, allergies, itemized cart totals and explicit payment timing.
- Successful advance **simulated** payment and stock deduction occur in one database
  transaction; failed/cancelled simulations do not submit orders. The displayed
  price total is rechecked server-side. Retried request IDs cannot deduct twice.
- Mixed prepaid and deferred rounds share a group; final settlement updates only
  unpaid orders. Fully prepaid groups can finish without an additional payment.
  Physical seat release remains a separate staff action.
- Groups have a five-second independent order/status and billing refresh, including
  item details, colour-coded status and ready alert. The existing takeaway and legacy
  order tracking paths are retained. Rejoin using the private code after session loss.
- Group billing includes item lines, unit prices, total, paid and outstanding, plus
  a consolidated PDF test receipt after settlement. New group/order references are
  G0001/O0001-style, per restaurant; historical records retain their original references.
  Private join codes are not display references and remain long, secure codes.
- Dashboard has separate current outstanding orders/bills across all dates; collected
  revenue remains restricted to paid orders on the selected Indian business date.
- Database changes are additive tables for original payment mode and display references.
  The development database setting is intentionally unchanged: use a separate staging
  database via SMARTDINE_V2_DEV_DATABASE_URL, never the existing live database.

## Local verification
- python -m unittest discover -s tests -v: 40 passed (32 previous + 8 new).
- python -m unittest test_dining -v: 4 passed.
- Python syntax checks and git diff --check passed.
- Tests use temporary SQLite databases and a simulated UI recorder, not a real browser.
  Streamlit runtime, PostgreSQL, actual phone layout and audio are not verified.

## Acceptance checklist before approval
1. Create a new staging environment and database; copy no production data unless
   explicitly authorized. Verify the backup and configure distinct staff credentials.
2. On two phones, create a four-person group on a six-seat table; join using private
   code, and create an independent two-person group. Verify isolation and occupancy.
3. Add dishes and adjust quantities; verify photos, price totals, per-portion notes,
   allergy acknowledgement and readable references. Fail/cancel advance simulation:
   kitchen and stock must remain unchanged. Succeed once; retry/double-tap.
4. Place a deferred round from another phone. Check both phones update New, Preparing,
   Ready and Served without manual refresh. Ensure cart typing is not reset by polling.
5. Review both groups in billing; verify paid and outstanding amounts and detailed PDF.
   Pay only the balance via online simulation or staff-confirmed cash, then clear seats.
6. Verify paid-only date-based revenue, live pending totals, CSV, stock, takeaway,
   service bell and sounds, branding, UI contrast, reconnect and repeated clicks.
7. Validate PostgreSQL additive migration on an isolated copy of legacy data and
   concurrent stock/seat allocation. Do not merge until all acceptance checks pass.

Known limits: real payments, tax invoices, production security and deployment are
separate work; historic display references are intentionally not migrated.
