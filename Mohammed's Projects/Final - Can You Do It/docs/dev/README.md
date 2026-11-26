# Dev-set experiments (2026-11-26)

Prompt changes are judged on `tests/commands_dev.csv` (17 rows) only, so the main
and hard test sets stay a fair test. Rule, fixed before any results: keep a change
only if Qwen + Gemma together get more dev rows right.

| Folder | Prompt | Qwen | Gemma | Together | Kept? |
|---|---|---|---|---|---|
| `0_current_prompt/` | as in run 2 | 8/17 | 4/17 | 12 | (starting point) |
| `a_clear_description/` | `clear` described as "make the screen blank" instead of "turn the face off" | 7/17 | 4/17 | 11 | no |
| `b_done_report/` | added "the pet reports back by itself" + one example | 4/17 | 8/17 | 12 | no (a tie) |
| `rules_first/` | keyword rules first, Qwen when no rule matches (run-2 prompt) | 13/17 (76.5%) | | | became the `--rules-first` mode |

Change (b) split the models: Qwen started copying the new example ("text: PARTY")
and dropped to 4, while Gemma started answering `unknown` to out-of-domain messages
and rose to 8.

## IMU skills (later on 2026-11-26), judged on dev + `tests/commands_imu_dev.csv`

| Folder | Prompt | dev: Qwen / Gemma | imu_dev: Qwen / Gemma | Together | Kept? |
|---|---|---|---|---|---|
| `imu_A_skills_only/` | report_imu + report_mood in grammar and prompt | 8 / 4 | 0 / 0 | 12 | (start) |
| `imu_B_with_examples/` | A + "are you upside down?" and "what kind of day are you having?" examples | 10 / 6 | 0 / 1 | 17 | yes (used in run 4) |
| `imu_C_report_wording/` | B, with report_imu described as "report how the pet is tilted and turned" (was "say how...") | 10 / 8 | 1 / 1 | 20 | yes (after run 4; test sets not rescored) |

Note on C: neither dev set had a "say" -> `report_imu` mistake even before the
change (that confusion showed up in test rows only), so the dev sets can't confirm
that specific fix; the gain is general. `report_mood` is still described as
"say how the pet feels".
