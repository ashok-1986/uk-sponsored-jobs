# Test the £9.99 payment in SumUp's sandbox

No real money and no real card. A sandbox merchant account only simulates payments.

## What you need to set

1. In the SumUp dashboard open Developer Settings, then Sandboxes, and create a sandbox merchant account.
2. While in that sandbox account, create an API key and copy its merchant code.
3. Set both values in two places:

| Where | Names |
|---|---|
| Render, service `uk-sponsorship-portal`, Environment | `SUMUP_API_KEY`, `SUMUP_MERCHANT_CODE` |
| Your local `.env` (never commit it) | the same two |

Test on Render: it has the sponsor data, and SumUp can reach its webhook. It cannot reach your own computer.

**While sandbox keys are on the live site, anyone can unlock Entry with SumUp's public test cards.** Keep the window short and do the clean-up at the end.

Also needed once: a role marked reviewed at `/admin/`, so that a shortlist has more than 3 employers. Without that the buy button does not appear.

## Test 1: a normal payment

1. Sign up with a new email address, open your shortlist and press "Unlock up to 50 employers, £9.99".
2. On SumUp's page pay with `4200 0000 0000 0091`, any future expiry date, any 3-digit code and any name.
3. SumUp's success page shows a button back to the site. Press it. You should see "Your Entry is active", and then up to 50 employers on your shortlist.
4. In the Neon SQL editor:

```sql
SELECT o.id, o.status, o.amount_pence, o.updated_at, e.tier, e.granted_at, e.expires_at
FROM orders o
JOIN users u ON u.id = o.user_id
LEFT JOIN entitlements e ON e.order_id = o.id
WHERE u.email = 'the-test-email'
ORDER BY o.id DESC;
```

Expect `status` = `paid`, `amount_pence` = `999`, `tier` = `entry`, `expires_at` empty (it never expires).

If pressing the button does nothing, SumUp's payment page is probably not on `checkout.sumup.com`, so the browser is blocking it. That address comes from SumUp's documentation; only a real checkout confirms it. The browser console names the blocked page.

## Test 2: the webhook, with the site asleep

SumUp does not send the student back by itself: they have to press the button. If they close the tab, only the webhook can unlock them.

1. Start a payment with a second new account, then wait 16 minutes on SumUp's page so Render goes to sleep.
2. Pay, then **close the tab without pressing the button**. Do not open the site.
3. SumUp retries a failed webhook after 1, 5 and 20 minutes and 2 hours. Wait 10 minutes.
4. Run the query above for the second account. If it says `paid`, the webhook did it, and `updated_at` shows when. If it still says `pending`, wait for the 20-minute retry.

If it never changes, settle it by hand: sign in as that account and open `/billing/checkout/success/?order=N`, using the `id` from the query. The page asks SumUp for the real status, so it cannot unlock an unpaid order.

## Test 3: a declined payment

Use `4012 0010 3746 1114` (simulated failure). No entitlement should appear, and the order must not be `paid`.

## Clean up

1. Put the live keys back on Render, or clear both values so no payment can start.
2. See what was unlocked during the test window, then delete those entitlements. Every order listed here used a sandbox key and paid nothing:

```sql
SELECT o.id, u.email, o.status, o.created_at FROM orders o JOIN users u ON u.id = o.user_id ORDER BY o.id DESC;

DELETE FROM entitlements WHERE order_id IN (1, 2);  -- replace with the test order ids
UPDATE orders SET status = 'failed' WHERE id IN (1, 2);  -- no money was taken, so do not leave them as paid
```

## What can fail on the free Render plan

- **Sleep.** After 15 idle minutes the first request takes about a minute. A student returning from SumUp may think the page is broken.
- **A missed webhook.** It may time out while the site wakes. Retries stop after about 2 and a half hours, and nothing else re-checks pending orders. A student who paid but was not unlocked still sees the buy button, and could pay twice.
- **Deploys and restarts.** The site migrates and loads data before it serves, so a payment made during a deploy waits.
- **Signed out on return.** Sessions end after 30 idle minutes. The student is asked to log in, then lands back on the success page.
- **SumUp outage.** The student sees that nothing was charged.

**Move to a paid Render instance before taking real money**, so the site does not sleep.
