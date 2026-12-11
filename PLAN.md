# Foundation plan: UK Sponsorship Portal (Pre-MVP, full-time mode)

Status: draft for Ashok's approval, 4 Dec 2026. No code is written until this plan is approved.

## Sources read

- `UK Sponsorship Portal - Analysis, Decisions and Build Plan.md` (root)
- `BRD - UK Sponsorship Portal.md` (root)
- `DESIGN.md` (root, visual style only)
- `founder/gaps.md`
- **No PRD in the folder.** The security rules below come from the session brief (OWASP ASVS L2, parameterised queries, an authorisation check on every record, strict CSP, security headers). If a PRD exists, it gets reconciled before any code is written.

## Facts checked today

- The gov.uk Content API (`/api/content/government/publications/register-of-licensed-sponsors-workers`) lists the register CSV as an attachment. Today's file is `SP_-_Worker_and_Temporary_Worker_Web_Register_-_2026-12-04.csv`. The URL changes with every update, so the ingest job finds it through the API instead of using a fixed link.
- Companies House "Free Company Data Product": a monthly snapshot of **live** companies, 470 MB zipped, with no API key needed. It covers live companies only, so dissolved companies and bodies that are not companies (NHS trusts, councils, most universities, sole traders) will not be in it.
- Django 6.x has built-in CSP (`SECURE_CSP`), Argon2 hashing, `LoginRequiredMiddleware` (deny by default), CSRF, and secure-cookie settings.
- On this machine: Python 3.13, uv 0.11, Docker 29 (daemon **not running**), git, gh. There is no local Postgres, so it runs in Docker.

## Stack

Python 3.13 · Django 6.1 · PostgreSQL (Docker) · uv · Docker Compose · GitHub Actions.
Runtime dependencies: `django`, `psycopg[binary]`, `argon2-cffi`, `gunicorn`, `whitenoise`. Nothing else.

1. Django already contains most of the security list as tested code: CSRF, CSP, headers, cookie flags, session rotation, Argon2, password reset, and an ORM that parameterises every query.
2. Pages are server-rendered with no JavaScript, so the CSP can be `script-src 'none'`, and a 360px phone gets plain, fast HTML.
3. Migrations are built in. Fuzzy matching uses Postgres `pg_trgm`, so there is no matching library.
4. Python suits the data jobs, which are CSV parsing and name normalisation.
5. One codebase and one image run two processes, `web` and `worker`. There is no Redis: rate limiting is about 20 lines on a Postgres atomic upsert.

**Deviation from the brief:** the "API service" is a `/api/` namespace inside the same Django service, not a separate process. This session it holds only a health check, because nothing consumes JSON yet. A separate API process would add a second deployable, CORS and token auth, with no consumer for any of them.

## Assumptions (change any of these before approval)

- A1. Founder docs stay **out of git** (`.gitignore`), because they name an adviser who must stay unnamed.
- A2. Companies House is read through the **bulk snapshot**, not the API. Searching 125k+ names through the API, rate limited at 600 requests per 5 minutes, would take more than 17 hours, and the API's search is itself fuzzy.
- A3. Running jobs 4 and 5 locally downloads real **public** data: the register (about 15 MB) and the Companies House snapshot (470 MB zipped, several GB once staged in Postgres). Tests use only fake fixtures, and no student data exists anywhere.
- A4. Match bands: **clean** = score ≥ 90 with one best candidate; **questionable** = 70–89, or a tie between candidates; **unmatched** = below 70 or no candidate (the row is kept). These are starting thresholds; the report shows the real distribution.
- A5. Register sanity check: a new file with fewer than 80% of the active version's rows is rejected.
- A6. Rate limits: login 5 per 15 min per email and 20 per 15 min per IP; register and reset 5 per hour per IP.
- A7. Sessions: idle timeout 30 min, cookie `__Host-` prefixed in prod, Secure, HttpOnly, SameSite=Lax. Lax rather than Strict, so links from emails work normally.
- A8. Passwords: at least 12 characters, a common-password check, no composition rules. No breached-password API, because that would mean an external call.
- A9. Part-time registration creates an account with `mode=part_time` and sends the same confirmation email. After login the account page sends the student to `/jobs/part-time/`, which is public, so no account is needed to use it. (Replaces the earlier "coming soon" waitlist.)
- A10. Email: console backend in dev, in-memory in tests, SMTP settings from env vars in prod. The provider is not chosen.
- A11. Hosting, region and the weekly scheduler are not chosen. The worker is a CLI command, and the README gives the cron line.
- A12. The wordmark is plain text, "UK Sponsorship Portal", until there is a product name.
- A13. On mobile the display type scales down with `clamp()`, because DESIGN.md leaves mobile composition undefined.
- A14. CI is written, but it can only be proven once the code is pushed to GitHub. I will not create a remote unless asked.

## Items

### 2. Repo scaffold

`git init`; `pyproject.toml` and `uv.lock`; Django project with apps `accounts`, `sponsors`, `reference`, `billing`; one `settings.py` driven by env vars (`APP_ENV=dev|test|prod`, where prod refuses to start without `SECRET_KEY` or with `DEBUG` on); `.env.example`; `.gitignore`; `Dockerfile` (one image); `docker-compose.yml` (`db`, `web`, `worker` under a `jobs` profile); `/healthz`; GitHub Actions running tests on a Postgres service, `makemigrations --check`, `check --deploy` with prod env, gitleaks (Docker image, no licence needed) and `pip-audit`; Dependabot for pip and Actions.

Verify: `docker compose up db` works; the test suite runs green; `check --deploy` with prod env reports no warnings; gitleaks on the repo is clean; pip-audit is clean.

### 3. Schema and migrations

- `users`: custom user, email as login, `email_verified_at`
- `profiles`: one per user, `mode` (full_time | part_time), timestamps
- `sponsor_ingest`: one row per version: source URL, sha256, published date, ingested_at, row count, status (loading | active | superseded | failed), error
- `sponsor_index`: version FK, organisation name, normalised name, town, county, type and rating, route
- `ch_company`: staging table for the Companies House snapshot (number, name, normalised name, status, postcode, post town, SIC 1–4, snapshot date)
- `companies_house_match`: one per sponsor row: CH number, name, status, postcode, SIC codes, `match_score`, `match_method` (exact | fuzzy | none), matched_at. Unmatched rows have null CH fields
- `soc_occupation`, `soc_degree_map`, `soc_skill_map`: loaded from CSV files in `data/soc/` by a command, so the CSVs are the editable source. Each map row has a `reason` text for BR-06. Only fake rows until the adviser's data arrives
- `entitlements`, `orders`: schema only, no payment logic *(11 Dec 2026: out of date. SumUp checkout code exists in `billing/views.py`; see PRD 8.3)*
- `audit_log`: event, user, IP, timestamp, detail (never passwords or tokens)
- `rate_limit`: key, window, count
- Legal copy and disclaimers: one file, `content/legal_copy.toml`, read with the stdlib. It is written fresh and marked as a draft for the solicitor

Verify: migrate from zero on a fresh database; `makemigrations --check` is clean; tests for the SOC loader (fake CSV), for every required legal-copy key existing, and for version pruning cascading to its rows.

### 4. Data job 1: sponsor register ingest

`manage.py ingest_register`: find the CSV through the gov.uk Content API → download → sha256, and skip if unchanged → validate the header → load into a new version in one transaction → sanity check (A5) → flip active → prune to the newest 4 good versions. On any failure: mark the version failed, store the error, exit non-zero, and leave the active version untouched. The web process never calls gov.uk and reads only the active version.

Verify (integration tests on fake CSVs): good file → active; bad header → failed, previous version still active; truncated file → rejected; same file twice → no new version; fifth version → oldest pruned; `/healthz` returns 200 during a failed ingest. Then one real run, showing the version row, row count and ingest date.

### 5. Data job 2: Companies House enrich and match

`manage.py match_companies_house`: get this month's snapshot (cached) → COPY into `ch_company` → normalise names (uppercase, `&`→AND, strip punctuation and LTD/LIMITED/PLC/LLP, split `T/A` trading names) → exact match on normalised name, with town as tie-breaker → `pg_trgm` similarity for the rest → write a match row for **every** sponsor row → report.

Report: total rows and unique organisations; percent clean, questionable and unmatched (A4); 50 questionable matches, chosen at random with a fixed seed, in `reports/ch_match_sample_<date>.csv` for hand checking. The real number is reported as measured. Non-company sponsors will push it down by design.

Verify: unit tests for the normaliser (suffixes, `&`, `T/A`, punctuation) and the matcher (exact, fuzzy, tie, unmatched kept). Then one real run with the printed report.

### 6. Auth

Register (email, password, mode) → always "check your email", so the response never reveals whether an account exists → signed verification link → login, blocked until verified → logout (POST only) → password reset (1-hour token, same response whether or not the email exists). Argon2id, `LoginRequiredMiddleware` (deny by default, public views opt out), DB sessions rotated at login, CSRF on every form, rate limits (A6, returning 429), and the same error message for an unknown email or a wrong password. Every query is scoped to `request.user`, with no object ids in URLs. Headers: CSP `default-src 'none'; style-src 'self'; font-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'`, HSTS (prod), nosniff, Referrer-Policy, X-Frame-Options DENY, COOP, Permissions-Policy.

Verify (tests): hash starts `argon2$argon2id$`; identical error text for both login failures; registering an existing email gives an identical response; an unverified user can't log in; expired tokens are refused; reset works end to end; logout rejects GET; CSRF is enforced; the 6th login attempt returns 429; part-time → account page (the waitlist was replaced, see A9; 11 Dec 2026); every non-public URL redirects anonymous users; headers and CSP appear on every response; audit rows are written with no secrets; a banned-phrase test fails if any template or legal copy says "will sponsor" or "guaranteed".

### 7. Design tokens and components

`static/css/tokens.css`: DESIGN.md colours, font stacks, type recipes, the 8px spacing scale and radii as CSS variables. `static/css/components.css`: masthead, primary and secondary pills (48px, above the 44px minimum tap target) and the utility footer, built mobile first from 360px. Inter and Geist Mono are self-hosted as woff2 (both OFL), because Helvetica Now Display is commercial and a third-party font CDN would loosen the CSP. All copy is written fresh.

Verify: screenshots at 360px and 1280px in the browser; no CSP violations in the console; pill tap targets ≥ 44px.

## Done means

Plan approved; items 2–7 built with one or more commits each; the test output shown; a README with run steps; a note listing what is still blocked on Phase 0 and the adviser's answers.

## Not built in this session

Payment, role discovery logic, shortlist ranking, CV features, part-time mode, real SOC mapping content.
