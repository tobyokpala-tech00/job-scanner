# ADR 005: Email alerts supply job IDs only; never search the network site

**Status:** Accepted (2026-11-19)

## Context
Professional-network job alerts surface roles that company sites sometimes miss. Searching that site with an automated browser risks the user's account and breaks its terms.

## Decision
The agent never searches the site, never signs in to it, and never drives it from the user's own logged-in browser. A read-only helper extracts job IDs from alert emails the user already receives. Each ID is opened on the public, logged-out posting page, paced at about one read per 1.5 seconds with a longer back-off after a rate limit. No CAPTCHA or bot check is ever bypassed. The reader snippets are not published in this repo.

## Consequences
- Coverage from this source depends on the alerts the user sets up.
- Alert rows merge into the company's own row (company + title) so a repost date cannot make an old role look new, and alert-only finds at scanned companies feed the recall report.
