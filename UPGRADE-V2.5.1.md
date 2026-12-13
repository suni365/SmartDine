# V2.5.1 — Live order status and assistance alerts

The successful-payment screen now leaves the payment dialog and opens a dedicated live tracking view automatically, without requiring the customer to follow a link or refresh the page. This view refreshes its kitchen state and dine-in assistance request state every five seconds. Past order buttons also refresh independently of the shopping cart. Failed or cancelled checkout remains in the original payment dialog; totals, payment idempotency, preferences, stock updates and restaurant/table routing are unchanged.

The staff assistance panel defaults to buzzer enabled. A newly pending request triggers a distinct audible cue and a red alert with the table and reason; the red card and pulsing indicator remain until acknowledgement. Acknowledged requests remain green until resolved. The original new-order sound remains separate. The assistance buzzer sounds once per new request, rather than continuously. Browser autoplay can be blocked, so use Test assistance buzzer and press the player Play control if needed. Keep the appropriate staff dashboard open. Muting audio does not suppress the visible alerts.

No schema changes or data migrations are needed for this patch. It is based on the already merged V2.5 release.

## Checks before release

- On two devices, pay a dine-in order, keep the automatically opened tracking screen visible, and use Kitchen to mark Preparing, Ready and Served. Each state should appear automatically within the refresh interval; Ready should show the green alert. Press Start another order and verify the same table and guest count, new cart and no duplicate payment.
- Repeat for takeaway, confirming the same unique pickup token is shown throughout, with Ready for collection and Collected labels.
- Return to the menu and confirm previous orders update automatically while typing a cooking preference or changing cart quantities.
- Call staff from a dine-in table before and after payment. Test speaker output on the staff browser. Verify the distinct new-request sound, persistent pulsing red alert, table and reason. Acknowledge and resolve; confirm the customer state updates on its own and the staff alert changes green and disappears respectively.
- Repeat failed, cancelled and duplicate-click payment checks on the actual phones.

Local: 32 tests pass, including 27 existing tests and five tests using the app functions with a simulated UI recorder and real SQLite data. Browser timers, audio policies, device layout and Supabase require actual deployment verification. No production data were used.
