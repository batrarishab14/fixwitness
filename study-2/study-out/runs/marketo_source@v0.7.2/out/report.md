## fixwitness: FAIL (1 check)

| Changed | Checked as | Result | Why |
|---|---|---|---|
| `integration_tests (dbt project)` | dbt | **FAIL** | If a `marketo_activity_open_email_data` row has an empty `activity_date`, in `stg_marketo__activity_open_email`, `email_send_id` changes from '70f1dcbebc5fbdd60aea04f337cd5069' to '0a0b813c67d37a17d6c43670fb3c01c9'. |

Not checked: `CHANGELOG.md` (documentation)

---

### `integration_tests (dbt project)`


**The fix changes output on 258 valid inputs.**

For example: If a `marketo_activity_open_email_data` row has an empty `activity_date`, in `stg_marketo__activity_open_email`, `email_send_id` changes from '70f1dcbebc5fbdd60aea04f337cd5069' to '0a0b813c67d37a17d6c43670fb3c01c9'.

Reproduce it: `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/marketo_source@v0.7.2/out/integration_tests_dbt_project/proof.json`

`integration_tests`: commit `2b66fcf69674` (original) vs working tree (fix); changed: `CHANGELOG.md`, `dbt_project.yml`, `integration_tests/dbt_project.yml`, `models/stg_marketo.yml`, `models/stg_marketo__activity_click_email.sql` and 5 more. dbt project: changed `stg_marketo__activity_click_email`, `stg_marketo__activity_email_bounced`, `stg_marketo__activity_email_delivered`, `stg_marketo__activity_open_email`, `stg_marketo__activity_send_email`, `stg_marketo__activity_unsubscribe_email`; compared `stg_marketo__activity_click_email`, `stg_marketo__activity_email_bounced`, `stg_marketo__activity_email_delivered`, `stg_marketo__activity_open_email`, `stg_marketo__activity_send_email`, `stg_marketo__activity_unsubscribe_email`; SQL on warehouse; tables `marketo_activity_open_email_data` (marketo_activity_open_email_data.csv), `marketo_activity_email_delivered_data` (marketo_activity_email_delivered_data.csv), `marketo_activity_send_email_data` (marketo_activity_send_email_data.csv), `marketo_activity_click_email_data` (marketo_activity_click_email_data.csv), `marketo_activity_unsubscribe_email_data` (marketo_activity_unsubscribe_email_data.csv), `marketo_activity_email_bounced_data` (marketo_activity_email_bounced_data.csv)

| Check | Result |
|---|---|
| Data unchanged | FAIL: 0 of 258 comparable valid inputs give the same output |
| Needs review | 42 of 42 inputs in review categories (inputs that break your dbt tests (stg_marketo__activity_click_email: not_null(activity_id); stg_marketo__activity_click_email: unique(activity_id); stg_marketo__activity_email_bounced: not_null(activity_id); stg_marketo__activity_email_bounced: unique(activity_id))) differ |

**What could go wrong:**

- **Values change.** If a `marketo_activity_open_email_data` row has an empty `activity_date`, in `stg_marketo__activity_open_email`, `email_send_id` changes from '70f1dcbebc5fbdd60aea04f337cd5069' to '0a0b813c67d37a17d6c43670fb3c01c9'.
  - case 000: `empty` input '' in `marketo_activity_open_email_data.activity_date` (changed); input shrunk to the rows that show it
  - stg_marketo__activity_click_email: row 1, email_send_id: '7ec239d77f703060eecc5af7ea44629d' -> '1a0490a7ced1c5bb301ff0b921820dee'
  - stg_marketo__activity_click_email: row 2, email_send_id: '37f7073b73d53de3480daa610a0628b0' -> '66abba846b6c050a135eb441dde060d1'
- **Values change.** If `activity_date` repeats the value of another row ('2020-05-09 19:46:36.000'), in `stg_marketo__activity_open_email`, `email_send_id` changes from '94063cfaaad74a90704042c5bcf48f13' to '3aa1898549631c6cec455a08930b2449' (and 1 more cell).
  - case 001: `duplicate` input '2020-05-09 19:46:36.000' in `marketo_activity_open_email_data.activity_date` (changed); input shrunk to the rows that show it
  - stg_marketo__activity_click_email: row 1, email_send_id: '7ec239d77f703060eecc5af7ea44629d' -> '1a0490a7ced1c5bb301ff0b921820dee'
  - stg_marketo__activity_click_email: row 2, email_send_id: '37f7073b73d53de3480daa610a0628b0' -> '66abba846b6c050a135eb441dde060d1'
- **Values change.** If `activity_type_id` is the number 0, in `stg_marketo__activity_open_email`, `email_send_id` for '2020-05-08T13:56:06' changes from '70f1dcbebc5fbdd60aea04f337cd5069' to '0a0b813c67d37a17d6c43670fb3c01c9'.
  - case 003: `numeric-format` input '0' in `marketo_activity_open_email_data.activity_type_id` (changed); input shrunk to the rows that show it
  - stg_marketo__activity_click_email: row 1, email_send_id: '7ec239d77f703060eecc5af7ea44629d' -> '1a0490a7ced1c5bb301ff0b921820dee'
  - stg_marketo__activity_click_email: row 2, email_send_id: '37f7073b73d53de3480daa610a0628b0' -> '66abba846b6c050a135eb441dde060d1'
- **Values change.** If a `marketo_activity_open_email_data` row has an empty `activity_type_id`, in `stg_marketo__activity_open_email`, `email_send_id` for '2020-05-08T13:56:06' changes from '70f1dcbebc5fbdd60aea04f337cd5069' to '0a0b813c67d37a17d6c43670fb3c01c9'.
  - case 004: `empty` input '' in `marketo_activity_open_email_data.activity_type_id` (changed); input shrunk to the rows that show it
  - stg_marketo__activity_click_email: row 1, email_send_id: '7ec239d77f703060eecc5af7ea44629d' -> '1a0490a7ced1c5bb301ff0b921820dee'
  - stg_marketo__activity_click_email: row 2, email_send_id: '37f7073b73d53de3480daa610a0628b0' -> '66abba846b6c050a135eb441dde060d1'
- **Values change.** If `activity_type_id` repeats the value of another row (10), in `stg_marketo__activity_open_email`, `email_send_id` for '2020-05-08T13:56:06' changes from '70f1dcbebc5fbdd60aea04f337cd5069' to '0a0b813c67d37a17d6c43670fb3c01c9' (and 2 more cells).
  - case 005: `duplicate` input '10' in `marketo_activity_open_email_data.activity_type_id` (changed); input shrunk to the rows that show it
  - stg_marketo__activity_click_email: row 1, email_send_id: '7ec239d77f703060eecc5af7ea44629d' -> '1a0490a7ced1c5bb301ff0b921820dee'
  - stg_marketo__activity_click_email: row 2, email_send_id: '37f7073b73d53de3480daa610a0628b0' -> '66abba846b6c050a135eb441dde060d1'
- **Values change.** If `campaign_id` is the number 0, in `stg_marketo__activity_click_email`, `email_send_id` changes from '7ec239d77f703060eecc5af7ea44629d' to '1a0490a7ced1c5bb301ff0b921820dee' (and 99 more cells).
  - case 006: `numeric-format` input '0' in `marketo_activity_open_email_data.campaign_id` (changed)
  - stg_marketo__activity_click_email: row 1, email_send_id: '7ec239d77f703060eecc5af7ea44629d' -> '1a0490a7ced1c5bb301ff0b921820dee'
  - stg_marketo__activity_click_email: row 2, email_send_id: '37f7073b73d53de3480daa610a0628b0' -> '66abba846b6c050a135eb441dde060d1'
- **Values change.** If a `marketo_activity_open_email_data` row has an empty `campaign_id`, in `stg_marketo__activity_click_email`, `email_send_id` changes from '7ec239d77f703060eecc5af7ea44629d' to '1a0490a7ced1c5bb301ff0b921820dee' (and 99 more cells).
  - case 007: `empty` input '' in `marketo_activity_open_email_data.campaign_id` (changed)
  - stg_marketo__activity_click_email: row 1, email_send_id: '7ec239d77f703060eecc5af7ea44629d' -> '1a0490a7ced1c5bb301ff0b921820dee'
  - stg_marketo__activity_click_email: row 2, email_send_id: '37f7073b73d53de3480daa610a0628b0' -> '66abba846b6c050a135eb441dde060d1'
- **Values change.** If `campaign_id` repeats the value of another row (2314), in `stg_marketo__activity_click_email`, `email_send_id` changes from '7ec239d77f703060eecc5af7ea44629d' to '1a0490a7ced1c5bb301ff0b921820dee' (and 99 more cells).
  - case 008: `duplicate` input '2314' in `marketo_activity_open_email_data.campaign_id` (changed)
  - stg_marketo__activity_click_email: row 1, email_send_id: '7ec239d77f703060eecc5af7ea44629d' -> '1a0490a7ced1c5bb301ff0b921820dee'
  - stg_marketo__activity_click_email: row 2, email_send_id: '37f7073b73d53de3480daa610a0628b0' -> '66abba846b6c050a135eb441dde060d1'

Proof ID `f45f1ac5cb805dda` · re-check with `fixwitness replay /home/runner/work/fixwitness/fixwitness/study-out/runs/marketo_source@v0.7.2/out/integration_tests_dbt_project/proof.json`
