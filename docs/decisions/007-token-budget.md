# ADR 007: Token budget

**Status:** Accepted (2026-11-30)

## Context
Each run re-reads the runbook and spends tokens on narration, discovery and fixes. The 411-line runbook had grown with history and rules that code already enforced.

## Decision
- Cut the runbook to about 80 lines (about 70% fewer instruction tokens per run): rules live in code, history lives in a changelog the run does not read.
- New-company discovery runs monthly, starting with companies that the recall report flagged and dead feeds.
- At most 2 self-repair fixes per run (about 10 minutes); a clean run spends nothing on repair.
- Large data never passes through the conversation; only summaries, queues and rows to judge do.

## Consequences
- Tokens go to verification and judgment, where the model adds value.
- Discovery is slower; the recall report points it at the gaps that matter.
