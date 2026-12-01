# Decisions log (owner decisions; newest first)

## 1 Dec 2026: the package name waits for the scope
- **Why it matters:** the PyPI name `fixwitness` belongs to another project (adondada/fixwitness, "Prove that a regression test actually detects the bug your patch fixes", versions 0.1.0 and 1.0.0, uploaded 2026-08-06). `pip install fixwitness` installs theirs, and a trusted publisher for that name cannot work.
- **Decision (owner):** the scope of the product will expand first; the name is chosen after that, to fit the wider scope. **Do not register any PyPI name, create the `pypi` publisher, or tag a release until the owner says so.** Do not rewrite install lines yet.
- **Naming checklist for later:** (1) free on PyPI, GitHub, and a domain; (2) no trademark conflict (search before deciding); (3) fits the expanded scope, not only dbt or SQL; (4) short and pronounceable; (5) the command the user types can stay the same or change with a documented alias.
- Candidates that were free on PyPI on 1 Dec 2026 (re-check before use): fixwitness-check, fixwitness-diff, fixwitness-cli, fixwitness-dbt, fixwitness-tool.
- A rename of the GitHub repository keeps redirects; the Zendesk pull request and the paper link to batrarishab14/fixwitness, so record any rename in CHANGELOG.md and CITATION.cff.

## 1 Dec 2026: other decisions
- Zendesk #284: pull request submitted by the owner (fivetran/dbt_zendesk#306). Say nothing public about it until merged.
- Gemini/Jules: not available in the owner's region; Gemini CLI works only with a free key and a small model; Gemini work is limited to text tasks and cards in study/GEMINI_TASK_CARDS.md.
- Weekly Claude usage: owner allowed spending up to about 95%. Be lean; no polling.
- Build chats may start only on code that PR #26 did not touch (merged on 1 Dec); all numbers reported must come from a command.
