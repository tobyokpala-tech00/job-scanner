# ADR 004: Human-approved self-repair, never self-modifying live code

**Status:** Accepted (2026-11-30)

## Context
The agent's full reads regularly expose parser misses. Letting it patch live code would fix some and silently break others; asking the human to write every fix wastes the model's best evidence.

## Decision
`issues.py` turns disagreements and reported mistakes into issues. For a fixable one the agent works in a copy of the code: it adds the real sentence as a learned fixture (which must fail before the fix), makes the smallest change, and calls `propose`. Propose refuses unless every test passes and it reports how many answers change in a replay over real past titles and locations. The human replies "approve F#" or "reject F#". Approve applies, re-runs all tests and rolls back automatically on failure. Reject is remembered and never proposed again.

## Consequences
- Live code changes only with a yes, and only with a permanent test.
- Fixes wait for a reply; the cap of 2 per run keeps review effort small.
- First approved fix: F1, 2026-11-30 ("experience of 6+ years" read as unstated).
