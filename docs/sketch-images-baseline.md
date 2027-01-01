# Sketch images: baseline

Taken from `origin/main` at `ffa72d0`, before any page change. 279 tests passed.

## Visible words

From `uv run scripts/word_count.py` (test database, fixed match-run figures). Visually hidden text is not counted. Words drawn inside images are not counted.

| Section | Words |
| --- | --- |
| Homepage: What you can do here | 38 |
| Homepage: The stakes | 87 |
| Homepage: What you can check | 119 |
| Homepage: How the match works | 54 |
| Homepage: Dated evidence | 85 |
| Sign-up: whole form panel | 42 |
| Role discovery: start state ("Your roles") | 54 |
| Shortlist: no roles chosen | 14 |
| CV pack: hero | 70 |
| Sponsor search: empty result | 30 |
| 404: hero | 20 |
| 500: hero | 22 |

## Existing images

| File in `static/images/` | Used on | Note |
| --- | --- | --- |
| `sketch-town.webp` | Homepage, under the three pillars | Has text in it ("Where you live", "Walk from station", "Sponsor on the register", "Street elevation") and dotted walking routes |
| `sketch-high-street.webp` | Part-time page | Replaced on 31 December 2026 by the three `street-*` layers |
| `sketch-records.webp` | Stories index | Has text ("Register", "Name match", "Your shortlist") and a person |
| `hero-companies.svg`, `hero-disciplines.svg`, `hero-jobs.svg`, `thumb-matching.svg`, `thumb-register.svg` | Not checked | |

The three sketches break the "no text in images" rule, and `sketch-town` also draws routes and a home. `sketch-town` should be regenerated, not reused.
