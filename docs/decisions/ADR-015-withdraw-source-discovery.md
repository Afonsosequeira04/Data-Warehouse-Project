# ADR-015: Withdraw the automated source discovery agent

## Status

Accepted (2026-12-01).

Supersedes [ADR-009](ADR-009-source-discovery-agent.md).

## Context

ADR-009 (Proposed, never accepted) described a source discovery agent: a weekly OpenCode agent running on GitHub
Actions that would inspect public information about candidate data sources and open a proposal, with no ingestion
code and no AWS or Databricks credentials. A later revision allowed an undocumented source to be investigated with
REA (a third-party reverse-engineering tool) in a separate manual run.

The phase that would have built it (old P12) was listed as a regular, non-optional roadmap phase that counted toward
portfolio completion.

Three things changed that judgement:

1. **The source set is closed for this project.** Six public sources are selected and documented in
   `docs/data-sources.md`, and the remaining work is to make them correct, tested and explainable. Adding a seventh
   source would add ingestion code and a new spike, not a new capability.
2. **The agent's value is unproven and its cost is not.** A weekly agent that opens proposals nobody asked for
   produces review work, not data. It also needs a model budget, a GitHub permission model and an approval flow that
   the repository does not have.
3. **REA is the wrong dependency for this repository.** It is a third-party reverse-engineering tool with its own
   licence and terms-of-use questions. Using it to inspect an undocumented public endpoint, in a portfolio project
   whose claim is "reproducible ingestion from documented public APIs", weakens the claim rather than strengthening
   it.

Withdrawing the phase also removes the only remaining dependency on ADR-009, which can therefore be closed instead of
being carried as a permanently Proposed decision.

## Options

### Option 1: Keep the discovery agent as planned

Accept ADR-009 and build the agent in a later phase.

**Trade-offs:**
- Pros: demonstrates agent-assisted, governed source discovery; a distinctive portfolio item.
- Cons: an unproven capability that produces proposals rather than data; a model budget and GitHub permission model
  to design and defend; REA as an extra dependency with unresolved terms; the phase competes for time with P9, P10
  and P11, which produce data and results the portfolio actually needs.
- Rejected.

### Option 2: Withdraw the agent and keep source selection manual (chosen)

Remove the phase and the agent from the architecture. New sources are added, if ever, by a normal phase or chore
following the selection criteria in `docs/data-sources.md`, with a spike and a business question assigned by Afonso.
REA is not used anywhere in this repository.

**Trade-offs:**
- Pros: the roadmap contains only work that produces data, tests or operational value; no model budget, no
  third-party reverse-engineering dependency, no automated PR noise; the selection criteria in `docs/data-sources.md`
  remain the single documented way to add a source; the portfolio claim stays honest ("documented public APIs, no
  scraping, no reverse engineering").
- Cons: the project loses an "agentic" showcase item. This is accepted: the platform demonstrates data engineering,
  not agent orchestration.
- Chosen.

### Option 3: Withdraw the automated agent but keep REA as a manual tool

No scheduled agent, but keep a documented manual REA procedure for undocumented sources.

**Trade-offs:**
- Pros: keeps the reverse-engineering capability available if a source ever needs it.
- Cons: a documented procedure nobody uses still needs licence review and maintenance; it invites exactly the
  undocumented-endpoint ingestion the selection criteria exclude.
- Rejected.

## Decision

The source discovery agent is withdrawn. It is not a phase, it does not count toward the definition of portfolio
completion, and it is not implemented. REA is not part of this repository, in any workflow, scheduled or manual.

Source selection is manual and documented:

- a real analytical need tied to an approved business question;
- real external data;
- free or free-tier access;
- a documented access method (a published API, feed or download — not an undocumented endpoint);
- a licence compatible with the project;
- a volume appropriate to the portfolio scope.

Geography is not a criterion. Adding a source is a normal phase or chore: spike, fixture, producer, Bronze, tests.

## Consequences

- ADR-009 is Superseded by this ADR. Its body stays as written; it is the record of what was proposed in November
  2026 and never accepted.
- The old P12 is withdrawn and its number is not reused; the roadmap ends at P13 (hardening).
- The definition of portfolio completion no longer mentions a discovery agent.
- `docs/NOTION_PROJECT_PLAN.md` keeps a short "Withdrawn" note where the phase used to be, so a reader who remembers
  P12 finds the explanation instead of a silent gap.
- No code, workflow, permission or secret changes: nothing was ever built for this phase.

## References

- [ADR-009](ADR-009-source-discovery-agent.md) — Superseded by this ADR
- `docs/data-sources.md` — source selection criteria and decision log
- `docs/business-questions.md` — the questions a new source would have to answer
