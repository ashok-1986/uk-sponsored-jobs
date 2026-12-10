# What is still blocked

State on 6 Dec 2026. Each line names what it waits on.

## Waiting on the adviser

- **Target roles of the 10 students already served.** This is the only input the Phase 0 gate needs: run the index against those 10 students and check it reproduces the adviser's hand-made shortlists. Role discovery was built before this arrived, on editorial degree and skill mappings that nobody has reviewed (see `data/soc/README.md`).
- **182 SOC mappings set aside for review.** They were written for SOC 2010 groups that SOC 2020 split or renamed. They are in `data/soc/review/`.
- **Industry-to-occupation mapping.** The shortlist links employers to roles through the SIC codes on their Companies House record, using `data/soc/sic_map.csv` (170 rows, 54 occupations, drafted 6 Dec 2026, no cited source). Until the adviser reviews it, the shortlist says the link is our own draft. See `data/soc/README.md` for its known limits.
- **The personality or aptitude test link.** It decides whether the add-on slot is filled or dropped. The site does not use the word "psychometric" anywhere, and a test guards that.

## Waiting on a founder decision

- **Selling the shortlist.** The role filter now works through industry codes (see "Waiting on the adviser"), but nothing enforces the free tier: the shortlist is public, shows up to 50 employers and headlines "50 sponsors found" when the true count is higher. The PRD's free tier is the match count plus 3 named employers. This blocks the pricing page and selling Single Scan until the free tier is enforced and the adviser has looked at the industry mapping.
- **The adviser's name in git history.** It was removed from every file on 6 Dec, but older commits and the message of commit `cae1a2f` still contain it, and the GitHub repo is public. Removing it needs a history rewrite and force-push, or making the repo private.
- **Product name and domain.** The wordmark is plain text until then. The domain also decides HSTS preload, which is hard to undo, so it is off (`security.W021` is silenced with a comment).
- **Hosting, region and the weekly scheduler.** The privacy policy says the country will be named before launch. The reverse proxy must also cap request size: Django only checks a CV's size after the upload has arrived.
- **Email provider.** Prod reads SMTP settings from env vars; dev prints emails to the console.
- **Merchant of record.** SumUp checkout is built (`billing/views.py`), but `PRD.md` still lists Paddle or Lemon Squeezy, and no sandbox payment has been made.
- **Part-time data source.** The part-time page (`/jobs/part-time/`) builds outbound Reed and Indeed searches for seven roles, plus work-hours guidance, so it needs no data source. Reed's link shape was checked against Reed's own links on 10 December 2026. For Indeed, the page loaded and returned part-time listings, but the filter chip was not seen. The editorial SOC list in `jobs/services.py` is used only by role discovery's `mode=part_time`, which nothing links to. An in-house part-time shortlist still needs a data source.
- **Graduate visa length.** The visa runway calculator assumes 2 years. GOV.UK says 2 years for applications on or before 31 December 2026 and 18 months on or after 1 January 2027. Not yet changed.

## Waiting on outside review

- **Solicitor review of `content/legal_copy.toml` and `templates/legal/privacy.html`.** The legal copy is marked `status = "draft"`. The privacy policy was corrected on 6 Dec to match what the code does, and still needs a solicitor.
- **Audit-log retention period.** The audit log holds no emails or passwords, but nothing deletes old rows yet.

## Open questions

- **Leftovers of the job-board scope.** `PRD.md` 1.1 (7 Dec) dropped the applications pipeline, saved roles, employer posting and salaries, and puts the account page at `/account/`. Still in the code, to delete: `/jobs/dashboard/` and its template, the `SavedRole` model (it needs a migration), the orphan `templates/jobs/post.html`, and the unrouted `jobs.views.checkout_start`.
- **Which pages need login.** `PRD.md` 1.1 records sponsor search, companies, vacancies, role discovery and the shortlist as public in the current build, which suits search traffic (§8A.1 and open question 8). It waits on the founder's confirmation; making any of them private means changing the `PUBLIC` list in `config/tests.py` on purpose.
- **`PRD.md` and `PLAN.md` disagree on scope.** The PRD added payments, CV Pack and part-time mode, which the first build brief excluded. `PLAN.md` has not been reconciled with it.
