# Invite gate: choose A or B

**Today.** One shared code in the `INVITE_CODE` env var. The register form asks for it. To change it, edit the var on Render and redeploy. Django admin cannot create codes (admin is not installed). Earlier notes said it can. That is wrong.

## Option A: drop the gate (recommended)

Keeps the per-IP sign-up limit and email verification. The founder never needs a backend login.

Setting the env var alone does **not** work. `env("INVITE_CODE", "")` refuses an empty value in prod, so the app would not start. Option A needs:

1. In `config/settings.py`: `INVITE_CODE = os.environ.get("INVITE_CODE", "")`
2. On Render: clear `INVITE_CODE` (set it to empty, or delete it).

To bring the gate back, set `INVITE_CODE` on Render again.

Check first: the limit is 5 sign-ups per hour per IP. Students on one campus network share an IP, so a group sign-up session will hit it.

## Option B: codes you can create yourself

An `InviteCode` model (code, uses_left, created_at) and a way for staff to generate codes. The register form accepts the env code or a live DB code. This needs a migration. It also needs Django admin to be installed and secured first, so it is more work than the "about 40 lines" first estimated.

**Question for Ashok and Nimish: A or B?** No change to the gate is made until you choose.
