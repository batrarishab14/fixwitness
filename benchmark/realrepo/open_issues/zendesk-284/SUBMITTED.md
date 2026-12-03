# Zendesk #284: pull request submitted

- Submitted by the owner on 1 Dec 2026: https://github.com/fivetran/dbt_zendesk/pull/306 (resolves fivetran/dbt_zendesk#284).
- Text: PR.md in this folder (as submitted, minus its two heading lines). Fork branch: batrarishab14/dbt_zendesk `fix-unreplied-ticket-count`.
- Status: open, waiting for maintainers. Nothing to claim publicly until it is merged (docs/launch/POSTS.md rule: say nothing about it until merged; then add one line with the link).
- If maintainers comment: reply on the pull request, answer only what they ask, and do not change the fix without checking it still passes `dbt test` on the integration seeds.

## Outcome (2 Dec 2026)
- Closed by a Fivetran maintainer (`fivetran-savage`) on 2 Dec 2026 with this comment: "thanks so much for opening a PR to address this! We have already addressed it in a patch release that will go out later today. v1.11.1 will include the fix. I'm going to close this PR but we welcome additional contributions."
- Their fix (their PR #305, v1.11.1) changes the same two lines the same way (`total_agent_replies < 0` to `= 0`).
- What this is and is not: the maintainers confirmed in writing that the bug was real. Our pull request was not merged and no fix of ours shipped. State it exactly that way anywhere it is mentioned.
- The email itself is the owner's evidence; it contains personal addresses and is not stored in this repository.
