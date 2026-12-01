# ADR 001: Code for rules, LLM for judgment

**Status:** Accepted (2026-10-23, reinforced 2026-11-30)

## Context
Early versions had the agent write parsers and the pipeline from scratch on each run. Results drifted between runs, counts were sometimes typed by hand, and about 25 minutes per run went to rewriting code that already existed.

## Decision
Anything that should give the same answer twice lives in tested Python: parsing, filtering, dedupe, scoring, tiering, counts, integrity asserts, the spreadsheet. The LLM does only what needs reading and judgment: grading roles against the profile, full reads of ambiguous postings, and drafting code fixes. The agent may not edit `fit()`, the tier rules or the asserts; if an assert fails, it fixes the cause.

## Consequences
- Runs are reproducible and every number is traceable to code.
- The runbook shrank, because rules moved into code with tests.
- New rules cost a code change plus a test, which is slower than editing a prompt but does not regress silently.
