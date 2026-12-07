# AIOLUTION SmartDine V2.4 — upgrade package

## Deploy
1. Back up your current repository and database before any release.
2. Extract the ZIP. In the GitHub SmartDine repository, upload these **five files together into the repository root**: app.py, store.py, schema.sql, presentation.py, requirements.txt. Commit them together. No need to delete any old files.
3. Keep .streamlit/config.toml, all existing Streamlit secrets, APP_URL, RESTAURANT_ID and database credentials unchanged. Never place secrets in GitHub.
4. Streamlit should rebuild dependencies automatically; if necessary reboot once after the commit. Verify the staff page footer says V2.4.
5. On startup, the existing database initializer creates two new tables if absent. The current restaurant, stock, orders, existing QR tokens and payment records are not reset. No manual SQL required. Existing database user needs CREATE TABLE permission.

## Test on the deployed app (simulated payments only)
- Owner > Menu & stock: add or edit a dish, select JPG/PNG/WEBP up to 5 MB, save, refresh customer menu. Replace or remove uploaded photo. Original sample image is the fallback for matching demo dishes.
- Owner > Branding: save restaurant name, tagline and logo. Refresh customer menu and verify.
- Owner > Tables & QR: scan Tables 02, 03 and 04 independently. Confirm table badge before ordering. Pay in simulation and confirm separate kitchen and billing records.
- Kitchen: enable sound and press Test sound. If autoplay is blocked, press play. Keep the kitchen tab open. New paid orders should appear within about five seconds and trigger a cue when sound is enabled and browser permits it.
- Kitchen: start preparing, mark ready, verify green pulsing customer indicator, mark served, verify final tracking status.
- Billing and customer tracking: download PDF test receipt. PDF is not a tax invoice.
- Owner > Overview: verify seven-day test revenue trend, average order and top dish against test orders.
- Test zero stock, replenishment, failed payment, order history, persistence after restart.

## Known boundaries
Payments are still simulated. Real gateway, live tax invoices, and full multi-restaurant staff provisioning/authentication are not part of this release. Local SQLite automated tests do not replace deployed PostgreSQL and mobile-browser validation. Browser autoplay may be blocked. PDF uses fonts for common Latin-script text; additional language fonts/layout need separate validation before international use.
