# ADR 002: The largest required years statement governs

**Status:** Accepted (2026-09-29)

## Context
Postings often state several numbers: "5+ years of product management, 6+ years total, 3+ years of SQL; 8 years preferred." An earlier "smallest number wins" rule showed a role as 5 years when it actually required 6, which put out-of-range roles at the top of the list.

## Decision
The governing minimum is the largest *required* statement about product, total, domain or people-management experience. Tool lines ("3+ years of SQL") and preferred lines never set it. An "or" alternative never raises it. "N years, or N-2 with an MBA" uses the MBA branch when the profile has one and shows both (`3 (MBA; 5 w/o)`). 6+ is dropped, 5 is a stretch, none found is "unstated" (never guessed from title or level).

## Consequences
- Conservative labels: a few genuine stretch roles look harder than they are.
- The rule is encoded in `lib.years()` and covered by the years fixtures in `selftest.py` (100+ parser fixtures in total), and the agent applies the same rule on full reads.
