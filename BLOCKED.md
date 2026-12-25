# What is still blocked

State on 6 Dec 2026, updated 11 Dec 2026 (docs audit, see the dated notes). Each line names what it waits on.

## Waiting on the adviser

- **Target roles of the 10 students already served.** This is the only input the Phase 0 gate needs: run the index against those 10 students and check it reproduces the adviser's hand-made shortlists. Role discovery was built before this arrived, on editorial degree and skill mappings that nobody has reviewed (see `data/soc/README.md`).
- **182 SOC mappings set aside for review.** They were written for SOC 2010 groups that SOC 2020 split or renamed. They are in `data/soc/review/`.
- **Industry-to-occupation mapping.** The shortlist links employers to roles through the SIC codes on their Companies House record, using `data/soc/sic_map.csv` (170 rows, 54 occupations, drafted 6 Dec 2026, no cited source). Until the adviser reviews it, the shortlist says the link is our own draft. See `data/soc/README.md` for its known limits.
- **The personality or aptitude test link.** It decides whether the add-on slot is filled or dropped. The site does not use the word "psychometric" anywhere, and a test guards that.

## Waiting on a founder decision

- **Selling the shortlist.** The free tier is enforced: signed-out and free visitors get the match count and 3 employers, Entry and above get up to 50. Still in the way of a sale: no page has a price or a buy button, a paid list over 50 has no paging, no careers link is shown, and the adviser has not looked at the industry mapping. The cap is per search, so a different location or match-quality filter names a different 3.
- **The adviser's name in git history.** It was removed from every file on 6 Dec, but older commits and the message of commit `cae1a2f` still contain it, and the GitHub repo is public. Removing it needs a history rewrite and force-push, or making the repo private.
- **Product name and domain.** The wordmark is plain text until then. The domain also decides HSTS preload, which is hard to undo, so it is off (`security.W021` is silenced with a comment).
- **Hosting, region and the weekly scheduler.** The privacy policy says the country will be named before launch. The reverse proxy must also cap request size: Django only checks a CV's size after the upload has arrived.
- **Email provider.** Prod reads SMTP settings from env vars; dev prints emails to the console.
- **Merchant of record.** SumUp checkout is built (`billing/views.py`), but `PRD.md` still lists Paddle or Lemon Squeezy, and no sandbox payment has been made.
- **Part-time data source.** The part-time page (`/jobs/part-time/`) builds outbound NHS Jobs part-time searches for seven roles, plus work-hours guidance, so it needs no data source. The NHS Jobs link shape (`keyword`, `workingPattern=part-time`, `location`, `distance`) was checked on 16 December 2026. NHS Jobs lists NHS employers only, so coverage is narrow. The editorial SOC list in `jobs/services.py` is used only by role discovery's `mode=part_time`, which nothing links to. An in-house part-time shortlist still needs a data source.
- **Graduate visa length.** The visa runway calculator now counts from the application date: 2 years up to 31 December 2026, 18 months from 1 January 2027 (GOV.UK, read 10 December 2026). It does not count the 3 years for a doctorate. Its under-6-months advice still mentions a visa extension, but GOV.UK says a Graduate visa cannot be extended.

## Waiting on outside review

- **Solicitor review of `content/legal_copy.toml` and `templates/legal/privacy.html`.** The legal copy is marked `status = "draft"`. The privacy policy was corrected on 6 Dec to match what the code does, and still needs a solicitor.
- **Audit-log retention period.** The audit log holds no emails or passwords, but nothing deletes old rows yet.

## Open questions

- **Leftovers of the job-board scope.** `PRD.md` 1.1 (7 Dec) dropped the applications pipeline, saved roles, employer posting and salaries, and puts the account page at `/account/`. `/jobs/dashboard/` is gone. Still in the code, to delete: the `SavedRole` and `billing.Application` models (each needs a migration), the orphan `templates/jobs/post.html`, and the unrouted `jobs.views.checkout_start`.
- **Which pages need login.** `PRD.md` 1.1 records sponsor search, companies, vacancies, role discovery and the shortlist as public in the current build, which suits search traffic (§8A.1 and open question 8). It waits on the founder's confirmation; making any of them private means changing the `PUBLIC` list in `config/tests.py` on purpose.
- **`PRD.md` and `PLAN.md` disagree on scope.** The PRD added payments, CV Pack and part-time mode, which the first build brief excluded. `PLAN.md` has not been reconciled with it.

## Audit notes, 11 Dec 2026

- **Prices.** Tiers are Free / Direction / Conversion. The one tier the code sells today is still called Entry; its final name is open. All prices are placeholders owned by the founders. Hard cap £19.99. The one place to change a price is `EntitlementService.TIER_PRICES` in `jobs/services.py`.
- **Price on sale.** Only Single Scan (£9.99) can be bought. `checkout_start` rejects Scan + CV Pack (£16.99) and 90-Day Access (£19.99), and no template has a buy button or a price. The £16.99 price students agreed to is not on sale.
- **Data analyst (SOC 3544).** The GOV.UK Temporary Shortage List page (read 11 Dec 2026) lists 3544 Data analysts at £34,900 standard and £28,600 lower rate. The Immigration Rules statement HC 791 (laid 10 Dec 2026, read 18 Dec 2026) lists "3544 Data analysts – all jobs" in Appendix Temporary Shortage List with a removal date of 31 July 2028. That applies to a certificate of sponsorship issued on or before that date. The change takes effect on 1 January 2027, and applications made with a certificate issued before that date are decided under the rules in force on 31 December 2026. So the 31 Dec 2026 claim is wrong. The salary figures above come from the older GOV.UK page and were not re-checked against HC 791. Verify them before selling a data analyst route.
- **Tests not run in this audit.** They need Python 3.13 and Postgres 17 (`pg_trgm`), which the audit sandbox lacks. The last result is whatever CI shows for `82af4d1`. About 170 test functions exist across the apps, plus Node tests for the motion maths.
