# Job Scanner: an AI agent with a human-approved self-repair loop

A scheduled AI agent that scans about 350 company careers sites twice a week, ranks product-management roles against a candidate profile, checks its top results against the live postings, and proposes fixes to its own code. A fix only goes live after a human approves it.

Built by **Toby Okpala**, product manager (payments / fintech), as a working example of putting an LLM inside a product: what the model should own, what it should never own, and how to keep it honest.

---

## The problem

A job search across hundreds of companies has three failure modes:

1. **Coverage.** The best roles are on company careers sites, not aggregators, and there are hundreds of sites.
2. **Accuracy.** Each wrong row (wrong years, wrong pay, closed posting, foreign location shown as US) costs the reader time and, soon, trust.
3. **Judgment.** "Does this role fit me?" means reading the required section of a posting against a resume. A keyword filter can't do that well.

A pure-code scraper handles (1) and fails (3). A pure-LLM agent handles (3) but drifts on (1) and (2): it miscounts, invents fields, and gives a different answer on each run. This project splits the work so each side does what it is good at.

## What it does

Every Tuesday and Friday an agent (Claude) runs the [runbook](docs/agent-runbook.md), in about 30-40 minutes (a light mid-week check runs on the other weekdays):

1. **Collect.** Browser snippets read public careers APIs (Greenhouse, Ashby, Lever, SmartRecruiters, Workday). LinkedIn job-alert emails supply extra job IDs (read-only; the agent never searches or signs in to LinkedIn). Job-board connectors (Dice, ZipRecruiter) add a third source.
2. **Normalize and filter (code).** Title filter, US-location test, dedupe across sources, years-of-experience and pay parsing, posting age, repost detection.
3. **Score and tier (code).** A deterministic `fit()` score plus rules for Tier 0 ("Best Match": fresh, US, years fit, pay above the configured floor, confident parse). Tiers 1-3 are big-tech roles, roles 3 days old or less, and roles 7 days old or less.
4. **Grade (LLM).** The agent reads the required section of each Tier 0-3 role against the candidate profile and gives an A-D grade with a one-line reason. Hard requirements in an absent domain are knockouts.
5. **Verify blind (code + LLM).** The top rows are re-read from the live posting without showing the first-pass values. Mismatches are reconciled field by field; ambiguous postings get a full read by the agent.
6. **Deliver (code).** A spreadsheet (ranked tabs, Coverage, Verification, Notes) and an email digest. Integrity asserts must pass before anything is written.
7. **Self-repair (LLM drafts, human approves).** When the agent's full read disagrees with the parser, it drafts a fix plus a regression test made from the real sentence, proves it, and asks for approval.

## How AI is used: the split

| Job | Owner | Why |
|---|---|---|
| Parsing years, pay, location, dates | Code (`lib.py`) | Same input, same answer. Testable with 100+ fixtures. |
| Filtering, dedupe, scoring, tiering | Code (`pipeline.py`) | Ranking must be explainable and stable between runs. |
| Every count in the sheet and digest | Code | LLMs miscount. Numbers are never typed by hand. |
| Integrity asserts | Code | The agent may not edit them; if one fails, it fixes the cause. |
| Grading a role against a resume | LLM | Needs reading comprehension and domain judgment. |
| Full reads of ambiguous postings | LLM | "5 years, or 3 with an MBA; 7+ preferred" is easy for a reader and brittle for regex. |
| Drafting code fixes | LLM | The model sees the real failure; code proves the fix. |
| Approving a fix | Human | The live code never changes without a yes. |

The rule of thumb ([ADR 001](docs/decisions/001-code-for-rules-llm-for-judgment.md)): **if two runs should give the same answer, it belongs in code. If it needs reading and judgment, it belongs to the model, and the model's output is checked.**

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        ATS[Public ATS APIs<br/>Greenhouse / Ashby / Lever /<br/>SmartRecruiters / Workday]
        ALERTS[Job-alert emails<br/>job IDs only, read-only]
        BOARDS[Job-board connectors]
    end
    subgraph Agent[Claude agent, scheduled 2x/week]
        PREP[prep.py<br/>config to browser snippets]
        BROWSER[Browser runs snippets<br/>compressed dumps]
        S1[pipeline.py stage1<br/>normalize, filter, parse,<br/>dedupe, fit, tiers]
        GRADE[LLM grades<br/>Tier 0-3 vs profile]
        VER[pipeline.py verify<br/>blind re-read of top rows]
        STEPB[LLM full reads<br/>of ambiguous postings]
        FINAL[pipeline.py final<br/>asserts, xlsx, digest, state]
        ISS[issues.py<br/>catch mistakes]
    end
    ATS --> BROWSER
    PREP --> BROWSER
    ALERTS --> S1
    BOARDS --> S1
    BROWSER --> S1 --> GRADE --> VER --> STEPB --> FINAL
    FINAL --> OUT[Spreadsheet + digest]
    FINAL --> ISS --> FIX[Self-repair loop]
```

Large data never passes through the model's context: snippets compress results in the page, and `collect.py` rebuilds them from files. The model sees summaries, queues and the rows it must judge.

## The self-repair loop

```mermaid
sequenceDiagram
    participant Run as Scheduled run
    participant AI as Claude
    participant Code as issues.py
    participant Human
    Run->>Code: final writes issues.json<br/>(parser vs full-read disagreements, reported mistakes)
    Code->>AI: fixable issue
    AI->>AI: copy the code, add the real sentence<br/>as a test (must FAIL first)
    AI->>AI: smallest change that passes
    AI->>Code: propose
    Code->>Code: all tests + replay over real past<br/>titles and locations, refuse on any failure
    Code->>Human: notification: F1, summary, what changes
    Human->>Code: "approve F1" or "reject F1"
    alt approve
        Code->>Code: apply, re-run every test,<br/>roll back automatically on failure
    else reject
        Code->>Code: remember, never proposed again
    end
```

Rules ([ADR 004](docs/decisions/004-human-approved-self-repair.md)): the agent never edits live code; a fix without a new failing-then-passing test is refused; at most 2 fixes per run; the learned test stays forever, so the same mistake fails the pre-run test if it comes back.

The first approved fix, **F1 (2026-11-30)**: the parser read "Product management experience of 6+ years" as *unstated*, because the number came after "experience of". The fix and its test are in `scanner/lib.py` and `scanner/learned_fixtures.json`; `test_selfrepair.py` replays the whole loop on that exact mistake.

## Quality and metrics

| | |
|---|---|
| Companies covered | about 350 |
| Roles per run (after filters) | 470-690 |
| Run time | 30-40 minutes (up to ~50 when a fix is drafted) |
| Parser fixtures | 100+ (`selftest.py`), plus learned fixtures from real mistakes |
| Regression replay | about 2,280 real past titles and locations (1,455 titles + 825 locations; a 600-entry sample ships here) |
| Runbook size | 411 lines cut to about 80 (about 70% fewer instruction tokens per run) |

**The Nov 30 audit.** Comparing 9 past spreadsheets and testing the code on made-up inputs found and fixed 10+ gaps, each now guarded by a test:

- 18 foreign jobs shown as US ("Toronto, ON, CA", "Tel Aviv, IL"): country is now checked before the state code.
- Repost logic aged brand-new jobs that shared a common title ("Senior Product Manager").
- Verification marked failed page loads as "verified": a re-read now counts only on HTTP 2xx with real text.
- 93 roles were found only through alerts at companies the scanner covered directly; these now appear in a "missed by direct scan" recall report.

Details: [docs/lessons-learned.md](docs/lessons-learned.md).

## Decisions and tradeoffs

| ADR | Decision | Tradeoff accepted |
|---|---|---|
| [001](docs/decisions/001-code-for-rules-llm-for-judgment.md) | Code for rules, LLM for judgment | More code to maintain; far fewer silent errors |
| [002](docs/decisions/002-largest-required-years.md) | The largest required years statement governs | Some "stretch" roles are labeled conservatively |
| [003](docs/decisions/003-blind-verification.md) | Blind re-read of top rows from the live posting | About 6 minutes per run |
| [004](docs/decisions/004-human-approved-self-repair.md) | Self-repair only with human approval | Fixes wait for a reply |
| [005](docs/decisions/005-email-alert-ids-only.md) | Alert emails supply job IDs only; never search LinkedIn | Less coverage from that source |
| [006](docs/decisions/006-retire-unverifiable-sources.md) | Retire sources that can't be verified | Fewer rows, all checkable |
| [007](docs/decisions/007-token-budget.md) | Token budget: short runbook, monthly discovery, 2 fixes per run | Discovery is slower |

## How to run

The tests use made-up data and need no browser, network or personal files.

```bash
pip install openpyxl
python3 scanner/selftest.py         # parsers: years, pay, US location, title filter, learned fixtures
python3 scanner/test_pipeline.py    # stage1 -> verify -> final on fake dumps; checks each audit fix
python3 scanner/test_selfrepair.py  # catch -> propose -> approve/rollback -> reject, on a real past mistake
```

Each prints `... OK` and exits 0. CI runs them on every push ([tests.yml](.github/workflows/tests.yml)).

To generate browser snippets from your own config:

```bash
mkdir -p config && for f in examples/*.example.json; do cp "$f" "config/$(basename "$f" .example.json).json"; done
python3 scanner/prep.py config work      # writes work/gen/*.js and work/gen/PLAN.txt
```

A full run needs an agent with a browser tool; the procedure is in [docs/agent-runbook.md](docs/agent-runbook.md). All personal preferences (pay floor, excluded employers, location order) live in `_settings` in `scanner_companies.json`, never in code.

## Repo map

```
scanner/
  lib.py              parsers: years, pay, location, dates, title filter
  pipeline.py         stage1 / verify / final: the deterministic core
  issues.py           self-repair loop: collect, propose, approve, reject, apply
  prep.py             config -> ready-to-paste browser snippets
  collect.py          rebuilds compressed browser dumps from saved files
  jobboards.py        job-board connector output -> pipeline dumps
  fresh.py            lighter mid-week "fresh check"
  js/                 browser snippets (public ATS + Workday APIs, blind verify)
  selftest.py, test_pipeline.py, test_selfrepair.py
  learned_fixtures.json   tests created from real, approved mistakes
  regression_corpus.json  public titles/locations replayed against every fix
examples/             fictional configs and candidate profile
docs/agent-runbook.md the LLM's instructions (prompt engineering)
docs/decisions/       ADRs 001-007
docs/lessons-learned.md
```

## Lessons learned

The short version: most bugs were found by comparing outputs across runs, not by reading code; "verified" must mean the page actually loaded; and the model is most useful when it is asked to prove a fix, not just write one. See [docs/lessons-learned.md](docs/lessons-learned.md).

## License

MIT. See [LICENSE](LICENSE).
