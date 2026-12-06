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

## Wheels (2026-12-02), judged on dev + imu_dev + `tests/commands_drive_dev.csv`

| Folder | Prompt | dev: Q / G | imu_dev: Q / G | drive_dev: Q / G | Together | Kept? |
|---|---|---|---|---|---|---|
| `drive_A_skills_only/` | drive, turn, spin, stop in grammar + prompt | 10 / 7 | 1 / 0 | 3 / 1 | 22 | (start; used in run 5) |
| `drive_B_with_examples/` | A + "advance 30 centimeters" and "swing left by 120 degrees" examples | 8 / 5 | 3 / 0 | 4 / 2 | 22 | no (a tie) |

With B, Gemma started using the drive example for unrelated messages ("open the
garage door" → `drive: forward 30 cm`), and Qwen answered several text and face rows
with `report_mood`.

`cant_do_check/` (after run 5): the "can't do" list + the new "ask" wording, on the
drive and dev sets (rules, qwen, rules+qwen). No dev row contains a "can't do" word;
the only answer that changed is "do a backflip" in rules+qwen: `spin` -> `unknown`.

## Demo rehearsal fixes (2026-12-03), judged on dev + imu_dev + drive_dev

New dev rows first (never the test sets): drive_dev "turn around" → `turn: left 180`,
"drive forwrd 2 feet" → `drive: forward 2 ft` ("creep backward 5 inches" was already
there); dev "look surprised" → `face: confused` (the closest face). Keep rule, decided
before running: the new rows go right, no row goes from right to wrong, and no total drops.
Laptop run, rules / qwen / rules+qwen, `rehearsal_fixes/before` and `after`.

Changes: keyword rules forgive one typo in moving words (5+ letters), treat a direction plus
a distance as a drive, and read "turn around" as 180; nothing may clear right after a face
(`skills.NEVER_AFTER`), in the rules and in the generated grammar; the few-shot example
"look confused, then clear your face" → `face: confused ; clear` became "look confused, then
tell me your mood" → `face: confused ; report_mood` (no test or dev row uses that pair).

| | dev | imu_dev | drive_dev |
|---|---|---|---|
| rules | 13 → 13 / 18 | 5 → 5 / 6 | 4 → **8** / 10 |
| qwen | 11 → 11 / 18 | 1 → 1 / 6 | 4 → 4 / 10 |
| rules+qwen (demo) | 16 → 16 / 18 | 5 → 5 / 6 | 6 → **9** / 10 |

Kept. No row went from right to wrong. Two side effects to know: Qwen's wrong answers
now often copy the new example (`face: confused ; report_mood`, `face: happy ; report_imu`)
where they used to copy the old one (`face: confused ; clear`): the same habit, still wrong
either way. And "look surprised" (`face: confused`, right both times) dropped from 0.585 to
0.285 confidence on the laptop, so there it would ask "Want me to?" instead of acting (on
the board it acted).

## Professor-style dev set (2026-12-03, later), judged on dev + imu_dev + drive_dev + prof_dev

`prof_fixes/before` (prof_dev only; the other sets' "before" is `rehearsal_fixes/after`) and
`prof_fixes/after`. No prompt or grammar change: `help` is hidden from the model, and wiggle is
a keyword rule. Keep rule: no row on any dev set goes from right to wrong.

| | dev | imu_dev | drive_dev | prof_dev |
|---|---|---|---|---|
| rules | 13 → 13 | 5 → 5 | 8 → 8 | 13 → **15** / 15 |
| qwen | 11 → 11 | 1 → 1 | 4 → 4 | 4 → 4 / 15 |
| rules+qwen (demo) | 16 → 16 | 5 → 5 | 9 → 9 | 11 → **13** / 15 |

Kept. The two demo-mode "misses" left on prof_dev are raw model answers with confidence
under 0.2 ("look angry" 0.01, "make me a coffee" 0.001), which the pet turns into refusals,
so the pet itself gets 15/15 (checked on the board with `tests/mqtt_eval.py`).

**Holdout (`tests/commands_prof_holdout.csv`), run once on the board after these fixes:**
the checker (`tests/mqtt_eval.py`) printed **13/15**. One row ("do a 360") was mis-scored by
a checker bug (it read the "thinking" status, before the model's answer); the board log shows
`spin` at 0.57 and the pet spun, so it is **corrected to 14/15 from the board log, with no
re-run**. The one real miss: "scoot forward a bit" (refused). Results:
`docs/prof_sets/holdout_board_run.csv` (the raw checker output, with the mis-scored row).

**Added after the holdout** (so the holdout result above doesn't include them):
- "drive in a circle" → refuse and suggest spin (`baseline.is_circle_drive`, in
  `pet.understand`). Affects no dev or test row except that holdout row.
- "scoot" / "scooch" as drive words (not typo-matched). Keep rule on the four dev sets:
  no answer changed on any row.

## The copied text example (2026-12-06), judged on dev + imu_dev + drive_dev + prof_dev

New dev rows first (from that night's board tries; never the test sets): "can you look a little
gloomy" → `face: sad`, "pout for me" → `face: sad`, "give me a big grin" → `face: happy`,
"light up a grin" → `face: happy`, and "pretend you just stepped off a roller coaster and print
YIKES" → `face: dizzy ; text: YIKES`. (The "act like the room is whirling around you, then spell
out WOW" phrase Mohammed suggested is a hard-set test row, so a different dizzy + text row was
written instead.) Keep rule: no dev row goes from right to wrong; the demo phrases ("type HELLO",
"yo put a smiley up", "you look like you need a nap") must still go to the model. Keyword
synonyms for gloomy/pout/grin were not an option: every face already has its 3 synonyms.
Laptop runs, results in `text_example_swap/`.

| model / demo mode | dev (23) | imu_dev (6) | drive_dev (10) | prof_dev (15) | right → wrong | "BRB" answers (qwen) |
|---|---|---|---|---|---|---|
| before (current prompt) | 11 / 16 | 1 / 5 | 4 / 9 | 4 / 13 | | 6 |
| A: BRB example → ("post the word LUNCH", "text: LUNCH") | 12 / 17 | 0 / 5 | 3 / 8 | 4 / 13 | 3 (show BYE…, how's your mood, do a full circle) | 0 (5 × "text: LUNCH") |
| B: A + ("it's a miserable rainy day", "face: sad") + ("you just won the jackpot!", "face: happy") | 12 / 17 | 1 / 5 | 3 / 8 | 5 / 13 | 2 (show BYE…, do a full circle) | 0 |
| C: BRB example → ("stick NOODLE up there", "text: NOODLE") | 12 / 17 | 1 / 5 | 3 / 8 | 4 / 13 | 1 (do a full circle: spin → unknown) | 0 ("text: NOODLE" appears instead) |

**None kept.** The finding: the model doesn't copy "BRB" because of that word; when it's unsure
it copies **whatever text example the prompt has** (BRB, LUNCH, NOODLE). Swapping the example
moves the copying around and costs other rows. Variant C came closest, but "do a full circle"
(a likely demo phrase) would go from spin to a refusal. The demo phrases went to the model in
every variant (the keyword rules weren't touched).

Also checked: the board's lower confidence than in run 5 ("yo put a smiley up" 0.37 vs 0.59)
isn't the board. With the current code the laptop gives 0.39 (and 0.48 for "you look like you
need a nap", 0.76 for "type HELLO", vs 0.49 and 0.80 on the board): the drop came with the
2026-12-03 prompt/grammar changes. The prompt cache gives the same confidence whether a message
comes first or after others (0.388 both).

## A stronger model? 1.5B and a LoRA fine-tune (2026-12-06), not adopted

Full write-up in docs/lab_log.md and training/README.md; per-row results in training/results/.
Pet accuracy and wrong actions use the pet's real order (stop words, can't-do list, keyword
rules, model confidence: ≥ 0.5 acts, 0.2-0.5 asks, < 0.2 refuses).

| | current 0.5B | 1.5B | LoRA round 1 | LoRA round 2 |
|---|---|---|---|---|
| dev, model only (54) | 20 | 32 | 42 | 42 (43 on the board) |
| dev, pet accuracy | 45 | — | 49 | **50** |
| dev, wrong actions | 4 | — | 5 | 3 (all from the rules) |
| dev, right → wrong (demo mode) | — | 5 | 1 | 0 |
| demo phrases (HELLO / smiley / nap) | 0.80 / 0.37 asks / 0.49 asks | broken / 0.91 / 0.70 | 0.98 / **text: happy** / 1.00 | 0.98 / 0.999 / 1.00 |
| board, s per command | 3.5 | 6.4 | — | 3.0 |
| run 7 test sets (52), pet accuracy / wrong actions | 47 / 1 | — | — | 48 / 3 |
| **blind set (15), pet accuracy** | **7** | — | — | 6 |

The dev sets and generated validation data said round 2 was clearly better; the blind set
(everyday chat and feelings) said it wasn't: it refuses anything that isn't a clear command.
Lesson: training data from one person's generator, judged on sets that person had read, can't
show how real people talk; that needs data from several people and an untouched blind set.
