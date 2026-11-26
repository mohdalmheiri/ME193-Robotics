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
