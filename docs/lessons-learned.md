# Lessons learned

Each entry: the bug, how it was found, the fix, and the test that guards it. Most were found in the 2026-11-30 audit, which compared 9 past spreadsheets (jobs that vanished between runs; jobs that alerts or job boards found but the company's own site didn't) and ran the code on made-up inputs.

## Big lessons

1. **Compare outputs across runs.** Reading code found few of these bugs. Diffing nine spreadsheets found most of them.
2. **"Verified" must mean the page loaded.** A check that treats an error page as a match is worse than no check.
3. **Ask the model to prove a fix, not just write one.** A failing test from the real sentence, then a passing one, then a replay over real history.
4. **Move rules out of the prompt.** Every rule that moved into code got a test and stopped drifting; the runbook got 70% shorter.
5. **Retire what you can't verify.** A source whose rows can never be checked costs more than it adds.

## Bugs and fixes

| Bug | How found | Fix | Guarded by |
|---|---|---|---|
| 18 foreign jobs shown as US ("Toronto, ON, CA", "Berlin, DE", "Tel Aviv, IL", "Hyderabad, IN") | Spreadsheet audit | Country checked before the state code; ambiguous codes (CA, DE, IL, IN) resolved by the city. Replayed against 825 real locations: only those cases changed | `selftest.py` location cases; `test_pipeline.py` "Toronto is dropped" |
| Repost logic aged brand-new jobs that shared a common title ("Senior Product Manager") | Jobs that looked old on their first day | A repost needs the old posting gone this run and live in the last 14 days; `seen_titles` gains `last_seen` and expires after 60 days | `test_pipeline.py` repost checks |
| Verification marked failed page loads (rate limits, server errors) as verified | Verification tab showed "matches" on rows that had 429s | Verified only on HTTP 2xx with real text; "closed" needs 404/410, closed wording or an API flag; failed reads can be retried | `test_pipeline.py` verify checks |
| 93 roles found only via alerts at companies scanned directly | Alert rows at covered companies | "Missed by direct scan" recall report in Needs Review and the digest | `test_pipeline.py` recall check |
| Two real postings with the same title and city merged into one | Missing rows at a large bank | Dedupe keeps two postings from the same source; company names canonicalized ("&amp; Co." = "Co.") | `test_pipeline.py` "both reqs kept" |
| Alert repost dates pushed old roles into Tier 0 | 18 cases in past runs | Alert rows merge into the company row on company + title and keep the older date | `test_pipeline.py` merge check |
| Title filter dropped real PM roles ("Senior PM, Merchant Support", "PM, Student Loans") | Audit of filtered titles | A title that plainly says PM / product manager / product owner beats the soft exclusion list; browser copy generated from `lib.py` | `selftest.py` title cases; JS/Python parity check |
| "(6+ years preferred)" hid the required number before it | Fixture review | Preferred cue now scoped to its own clause | `selftest.py` years cases |
| "or N years in a related field" raised the minimum | Fixture review | An "or" alternative never raises the minimum | `selftest.py` years cases |
| "5 vs 6 years": smallest number won when several were stated | Reader feedback | Largest required statement governs (ADR 002) | `selftest.py` years cases |
| Step B pay like "$185K", "up to 210k", "150.5K-200K" crashed or misread; "401(k)" read as pay | Crash on a full read | `lib.parse_range()` | `selftest.py` range cases |
| Coverage said "ok" for boards that returned 0 jobs | Dead feeds unnoticed for weeks | Honest status: failed / empty / partial / ok (no matching roles); 0 two runs in a row is "failed" | `test_pipeline.py` coverage checks |
| "Product management experience of 6+ years" read as unstated | Found while testing the self-repair loop with hard real-world phrasings | **F1**, first human-approved fix (2026-11-30): number after "experience of" is read | `learned_fixtures.json` F1; `test_selfrepair.py` |

## Sources retired

- Some alert senders: their postings could not be opened to verify, and copying them took about 15 minutes per run.
- One aggregator: blocked by a bot check on every run for three weeks.
- A job-board connector without a date filter: returned months-old roles in testing.
