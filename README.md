
# UK Sponsorship Portal

A bridge between international students and the gov.uk Register of Licensed Sponsors. It shows whether an organisation holds a sponsor licence. It never claims that a licence means a job offer or an offer of sponsorship.

As of 11 Dec 2026 the repo also holds role discovery, the shortlist (free cap 3, paid cap 50), vacancies, CV Pack code (switched off), a part-time search page, free tools, and SumUp checkout code (no buy button yet). `PLAN.md` holds the approved plan and its assumptions. `BLOCKED.md` lists what is waiting on someone else.

## Stack

Python 3.13, Django 6.1, PostgreSQL 17 (in Docker), uv, Docker Compose, GitHub Actions. Pages are server-rendered and work without JavaScript. One small module, `static/js/motion.js` (no dependencies, no build step), adds the motion; the CSP allows scripts only from this site, never inline.

## Motion

Built to Apple's fluid-interface rules (WWDC 2018 "Designing Fluid Interfaces"). On phones the account links live in a bottom sheet: a native popover, so it opens without JavaScript, enhanced by `motion.js`.

- Springs use Apple's two parameters, damping ratio and response, solved exactly so the motion is the same at any frame rate. Damping 1.0 (no overshoot) by default; 0.8 only after a flick, when the gesture carried momentum.
- The sheet follows the finger 1:1 after a 10px tap slop, resists when pulled past the top (rubber-band), and on release projects the flick's momentum to choose open or closed, handing the finger's velocity to the spring.
- Every animation starts from the on-screen value, so the sheet can be grabbed or reversed mid-flight without a jump.
- With reduced motion on, the same gestures cross-fade instead of sliding. The masthead is a frosted, sticky bar; with reduced transparency or high contrast it turns solid.

## Run it locally

You need Docker Desktop and [uv](https://docs.astral.sh/uv/). Commands are run from the repo root.

```sh
cp .env.example .env                      # PowerShell: Copy-Item .env.example .env
docker compose up -d db                   # Postgres on 127.0.0.1:5432
uv sync
uv run --env-file .env manage.py migrate
uv run --env-file .env manage.py test
node --test "tests/js/*.test.mjs"          # motion maths; needs Node 22 or later
uv run --env-file .env manage.py runserver
```

Open http://127.0.0.1:8000. In dev, emails (verification, password reset) print to the runserver console.

`--env-file .env` matters: without it `DEBUG` is off and runserver will not serve CSS. Every other setting has a dev default that matches `.env.example`.

## Data jobs

Both jobs run in the worker, never in the web process, so a failed run cannot take the site down.

```sh
docker compose run --rm worker ingest_register        # or: uv run --env-file .env manage.py ingest_register
docker compose run --rm worker match_companies_house
```

- **`ingest_register`** finds the latest register CSV through the gov.uk Content API, skips it if unchanged (sha256), checks the header and row count (a file under 80% of the active version's rows is rejected), loads it as a new version in one transaction, then keeps the newest 4 versions. On any error the active version stays live and the command exits non-zero.
- **`match_companies_house`** downloads the Companies House free bulk snapshot (about 470 MB zipped) into `var/ch/`, loads it into `ch_company` once per snapshot, matches every register row by normalised name (exact first, then `pg_trgm` fuzzy, with town breaking ties), keeps unmatched rows, and prints a report. It writes 50 questionable matches to `reports/ch_match_sample_<date>.csv` for checking by hand. The first load takes a long time and several GB of disk inside Postgres.
- **`load_soc`** replaces the SOC mapping tables with the CSVs in `data/soc/`. The web container runs it at every start, so a CSV change goes live with the next deploy.
- **`load_roles`** loads `data/roles/launch_roles.csv`, also at every start. A new or changed role is a draft; an unchanged one keeps its review. Students see "Not checked" and no employers until a person marks it reviewed at `/admin/`.
- **Staff access:** there is no sign-up for it. Make an existing account staff with `manage.py shell -c "from accounts.models import User; User.objects.filter(email='you@example.com').update(is_staff=True)"`, against the database you mean to change.

### Weekly schedule

No scheduler is chosen yet. A cron line for any Linux host with the repo checked out:

```cron
0 6 * * 1  cd /srv/portal && docker compose run --rm worker ingest_register && docker compose run --rm worker match_companies_house
```

## Configuration

All settings come from environment variables; see `.env.example`. `APP_ENV` is `dev`, `test` or `prod`. In prod every value must be set (except the optional `INVITE_CODE`) and `DEBUG` must be off, or the app refuses to start. Set `BEHIND_TLS_PROXY=1` only when TLS ends at a reverse proxy that sets `X-Forwarded-Proto` and `X-Forwarded-For`.

## Email check

1. In Render, set `RESEND_API_KEY` and `DEFAULT_FROM_EMAIL`.
2. In Resend, verify the domain that `DEFAULT_FROM_EMAIL` is on.
3. Sign up on the live site with a real address you own.
4. Confirm the link arrives and opens.

## Security, in brief

- Passwords: Argon2id only, at least 12 characters, common-password check.
- Login and sign-up never reveal whether an account exists: one error for a wrong email or password, and the same response for a new or a taken email at sign-up and reset.
- Rate limits in Postgres: login 5 per 15 minutes per email and 20 per 15 minutes per IP; sign-up and reset 5 per hour per IP.
- Deny by default (`LoginRequiredMiddleware`), CSRF on every form, sessions rotated at login with a 30-minute idle timeout, `__Host-` cookies in prod.
- Headers on every response: strict CSP (`default-src 'none'`, scripts and styles from this site only, nothing inline), HSTS in prod, `X-Frame-Options: DENY`, nosniff, Referrer-Policy, COOP and Permissions-Policy.
- Parameterised queries only: the ORM everywhere, and bound parameters in the few raw SQL statements (rate-limit upsert, Companies House matching).
- The audit log records security events without emails or passwords.

CI (`.github/workflows/ci.yml`) runs the tests, `makemigrations --check`, `check --deploy` with prod settings, gitleaks and pip-audit.

## Layout

| Path | What it holds |
| --- | --- |
| `config/` | Settings, URLs, health check (`/api/health/`), Permissions-Policy middleware |
| `accounts/` | Users, profiles, auth views, rate limits, audit log |
| `sponsors/` | Register ingest, Companies House load and matching |
| `reference/` | SOC mapping tables and loader, legal copy reader |
| `billing/` | Orders, entitlements and SumUp checkout (built, not on sale; only the Entry tier can be bought). Tiers are Free / Direction / Conversion (Entry's final name is open); prices are placeholders, capped at £19.99 |
| `jobs/` | Sponsor search, role discovery, shortlist, part-time links, vacancies, CV Pack code |
| `free_tools/` | Visa runway planner and register explainer |
| `render.yaml` | Render Blueprint: one free web service, Neon database, GitHub Actions data jobs |
| `content/legal_copy.toml` | Every legal line and disclaimer, in one file |
| `static/` | Design tokens, components, `js/motion.js`, self-hosted fonts (Inter and Geist Mono, SIL OFL) |
| `templates/` | Page templates and plain-text emails |
| `tests/js/` | Node tests for the motion maths |

Tests use fake data only (`@example.test` addresses, made-up organisations). No real student data is stored anywhere.
 8d170ad (Add README with run steps and the list of what is still blocked)
