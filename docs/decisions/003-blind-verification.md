# ADR 003: Blind verification of top rows

**Status:** Accepted (2026-09-29)

## Context
The rows a reader acts on are the top tiers. A parser error, a stale cached description, or a closed posting in those rows does the most damage. Re-checking with the first-pass values visible invites confirmation bias, in code and in the model.

## Decision
After grading, `pipeline.py verify` writes re-read snippets for every Tier 0-3 row plus a random audit sample of lower tiers. The snippets fetch the live posting and send no first-pass values. The code re-parses and reconciles field by field (title, location, years, pay, open/closed). A re-read counts as verified only on HTTP 2xx with real text; rate limits and errors are "not verified". "Closed" needs a 404/410, closed wording or an API flag. If the audit sample mismatches, a second round re-reads the affected sources. Rows the parser can't settle go to a full read by the agent.

## Consequences
- About 6 minutes per run.
- The Verification tab shows exactly what was checked, how, and what changed.
