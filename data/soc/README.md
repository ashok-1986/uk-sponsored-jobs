# SOC data

`manage.py load_soc` loads these files. It rejects any mapping whose code is not in `occupations.csv`.

## occupations.csv: official

All 412 SOC 2020 unit groups, with the code and job type exactly as GOV.UK publishes them in
[Skilled Worker visa: eligible occupations and codes](https://www.gov.uk/government/publications/skilled-worker-visa-eligible-occupations/skilled-worker-visa-eligible-occupations-and-codes),
copied on 2026-12-06. GOV.UK changes that page when the immigration rules change; copy it again then.

## degree_map.csv and skill_map.csv: editorial, not reviewed

These link degree subjects and skills to occupations, each with a one-line reason. They were written in
commit 7bffbd4 without a cited source. They are not the adviser's data and have not been checked against
the adviser's shortlists, which is the Phase 1 gate in `PRD.md`.

That first version did not use SOC 2020 codes: only 32 of its 181 occupations had the right code and title.
On 2026-12-06 each row was moved to the official code whose title matches the title the row was written for.
For example, "Programmers and software development professionals" moved from 2133 to 2134. Rows whose
intended title has no exact SOC 2020 equivalent were taken out rather than guessed. They are kept in
`review/` with the title they were written for:

- `review/unresolved_degree_map.csv`: 37 rows
- `review/unresolved_skill_map.csv`: 145 rows

Most are SOC 2010 groups that SOC 2020 split or renamed, such as "Medical practitioners" or "Nurses".
Choosing the right new code for each one needs the adviser.

On 31 Dec 2026, 7 degree rows and 9 skill rows were added so that common degrees and skills find roles.
They are also editorial and not reviewed.

## degree_aliases.csv and skill_aliases.csv: other ways to type the same thing

`alias,canonical`. The canonical value must be a subject or skill in the map, or `load_soc` rejects the file.
`reference/matching.py` reads them; they are not loaded into a table. Matching ignores case, punctuation and
filler words such as "BSc" or "in". A degree with no matching row may borrow from a shared main word.

## sic_codes.csv: official

All 731 SIC 2007 classes in the
[Companies House condensed list](https://resources.companieshouse.gov.uk/sic/), with the code and
description as published, copied on 2026-12-06. Companies House writes each company's `sic_codes` as these
five-digit codes. The loader uses the file to check `sic_map.csv`; it is not loaded into a table.

## sic_map.csv: editorial, not reviewed

Links each occupation to the industries that employ it. The register has no occupation data, so this is the
only way the shortlist can filter employers by role (`ShortlistService._filter_by_role` looks for the
occupation's industries among the sponsor's Companies House `sic_codes`). One row per occupation and SIC
prefix, with a one-line reason. A prefix of 2 to 5 digits stands for every official class that starts with it:
`62` is a division, `7112` a group, `74902` a single class. The loader expands the 170 rows into 1,137 rows
of `soc_sic_map`, and rejects a prefix that matches no official class.

Drafted on 2026-12-06 without a cited source. It is not the adviser's data and has not been reviewed.
It covers the occupations role discovery can return, except 3544, 3554, 4122 and 7211. Those were added without
industry links until a person has checked them, so their shortlist says "not checked". A test names them. Known limits:

- Occupations found in every industry (HR, finance, sales) are linked only to the industries where they are
  the core business.
- A sponsor's industry comes from its Companies House match, so a questionable match can carry the wrong one.
- Sponsors with no Companies House match, or no industry code on it, never appear once a role is selected.

## Part-time list

`PART_TIME_FRIENDLY_SOCS` in `jobs/services.py` is also editorial and was re-coded the same way.
These intended titles had no exact SOC 2020 match and were dropped: Elementary administration occupations,
Pharmacy and other dispensing assistants, Collectors, sales representatives and agents, Merchandisers and
window dressers, Sales occupations n.e.c., Elementary cleaning, security, storage and construction
occupations, Elementary occupations n.e.c., Healthcare assistants, Nursery nurses and assistants,
Childminders and related occupations, Teaching and other educational professionals n.e.c., Tourist
information clerks, Personal service occupations n.e.c., and Cleaning and housekeeping occupations n.e.c.
