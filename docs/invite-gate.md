# Invite gate: off (decided, option A)

Sign-up is open while we test willingness to pay, so more students can join. The per-IP sign-up limit (5 per hour) and email verification stay.

**On Render:** after this is deployed, clear `INVITE_CODE` (empty or deleted). Do not clear it before the deploy: the old code refuses to start without it.

To bring the shared code back, set `INVITE_CODE` again. No code change needed.

Codes cannot be created in Django admin (admin is not installed). Database codes are not built. They can come later as a growth feature.
