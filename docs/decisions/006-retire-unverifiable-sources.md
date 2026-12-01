# ADR 006: Retire sources that can't be verified

**Status:** Accepted 2026-10-23; amended 2026-11-30

## Context
Some sources produced rows that could not be opened and re-read: certain alert emails linked to pages that could not be fetched, and one aggregator was blocked by a bot check on every run for three weeks. Their rows took time to copy by hand and could never pass verification.

## Decision
A source stays only if its postings can be re-read from the live page. Unverifiable alert senders were dropped (saving about 15 minutes per run), and the blocked aggregator was retired. Job-board rows are kept but can count as verified in the top tiers only after a full read of the posting.

## Consequences
- Fewer rows, all checkable.
- Coverage lists every retired or failing source with its reason, so nothing is skipped silently.
