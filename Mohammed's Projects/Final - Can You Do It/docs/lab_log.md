# Lab log

## 2026-11-24: Stage 1, simulator first

No UNO Q yet, so today's work runs entirely on the laptop with a simulated pet.

- Built the MQTT listener (`src/pet.py`): paho-mqtt over websockets to
  test.mosquitto.org port 8080. Listens on `ME193/q/mohammed/cmd`, replies on
  `ME193/q/mohammed`, and publishes status on `ME193/q/mohammed/status` every 5 s.
- Skills whitelist (`src/skills.py`): `text`, `face` (happy, sad, sleepy,
  dizzy, confused) and `clear`. Anything else gets a polite refusal and the
  confused face.
- All hardware is in `src/hardware.py`. The fake matrix prints the 8 x 13
  grid in the terminal using the same frame string as the HW4 sketch. RealMatrix
  and RealIMU are placeholders pointing at the HW4 sketch and the HW6 MPU-6050 code.
- Reused the font and frame code from HW4 (mqtt-led-matrix) and MT1
  (unoq_scoreboard), and MT1's reconnect pattern.
- Checks run: 15 offline unit tests pass. Live on test.mosquitto.org,
  `text: Hi` → `I am done`, `dance` → refusal, long text scrolls, the status
  stays up to date, Ctrl+C and a `kill -9` crash both leave a retained
  `offline` status, and a dropped connection reconnects and subscribes again.

Next: when the board arrives, fill in RealMatrix (HW4 sketch + `Bridge.notify`)
and check whether the main loop has to run inside `App.run()`.

## 2026-11-25: Stage 3, a local language model (still no hardware)

Goal: a small on-device LLM turns plain English into pet commands, and a test
set compares two models against a no-AI keyword baseline.

**Setup**
- llama.cpp through llama-cpp-python 0.3.38, compiled CPU-only on the laptop
  (`-DGGML_METAL=OFF -DGGML_BLAS=OFF`) so it behaves more like the board.
- Models (4-bit GGUF, Q4_K_M): Qwen2.5-0.5B-Instruct (Apache 2.0) and Gemma 3 1B
  (Gemma Terms of Use, from bartowski's repo, which needs no login).
- GBNF grammar and prompt generated from the whitelist in `skills.py`.

**Problems along the way**
- The first model download failed with `CERTIFICATE_VERIFY_FAILED`: python.org's
  macOS Python can't find the system's HTTPS certificates. Fixed by having
  `download_models.py` use `certifi` when it's installed.
- The network was slow (about 0.6 MB/s), so only the Q4_K_M files were downloaded
  today. Q4_0 waits until it's tested on the board.

**Keeping the comparison honest**
- *Few-shot example count:* the plan said 6 examples, but `llm.py` has **7**. 7 is correct.
- *Few-shot examples too close to the test:* no exact overlap, but three examples
  were near-paraphrases of test rows ("order me a pizza" ≈ "make me a sandwich",
  "please show the number 7" ≈ "can you display 42", "print GOOD JOB and then
  grin" ≈ "say hi and then smile"). Replaced with "water my plants" → unknown,
  "let everyone know: BRB" → text, and "look confused, then clear your face" →
  multi-step, before any model was evaluated.
- *Baseline rewritten:* the first keyword baseline was written after the test
  rows had been drafted, and several rules matched specific rows (filler words
  "yo"/"plz"/"can you", the phrase "on the led matrix", "show the word", and
  prefix matching that caught the typo "sadd"). It scored 28/30. Rewritten from the
  skill descriptions only (each skill's own words plus at most 3 dictionary
  synonyms, whole words only, no typo or filler rules), it scores **27/30**,
  missing only the slang and typo rows.
- *Hard test set added after seeing the baseline score:* 27/30 for simple keyword
  matching showed the main set is too easy, because most rows contain the
  obvious keyword. Added `tests/commands_hard.csv`: 15 rows whose meaning is clear
  but whose obvious keywords are missing (3 each for text, face, clear, multi-step,
  out-of-domain). Because it was written *after* seeing a result, it's reported
  separately; the original 30 rows were not changed.

**Bugs found in my own code before the first real run**
- `llm.scores` is only filled when the model is loaded with `logits_all=True`
  (the code that filled it is commented out in llama-cpp-python 0.3.38), so the
  first confidence code would have read garbage. Now it reads the newest scores
  with `get_logits_ith(-1)`. `logits_all=True` would have cost hundreds of MB
  with Gemma's 262k-token vocabulary.
- There's no `token_is_eog()` in this version. The end-of-answer check uses
  `llama_cpp.llama_vocab_is_eog()` instead.

**Results (laptop, CPU only, 4 threads, Q4_K_M, 3 runs; answers identical in every run)**

| Method | Main (30) | Hard (15) | Refused out-of-domain (main / hard) | Avg time | Peak memory |
|---|---|---|---|---|---|
| Keyword rules | 90.0% | 20.0% | 100% / 100% | <1 ms | 34 MB |
| Qwen2.5-0.5B | 46.7% | 26.7% | 40% / 0% | 0.21 s | 907 MB |
| Gemma 3 1B | 26.7% | 13.3% | 20% / 0% | 0.31 s | 1683 MB |

Laptop timings are not board timings.

**Failures and unexpected results**
- *Gemma did worse than Qwen,* even though it's twice the size and was picked
  for its instruction following. It answered `face: confused` to 13 of the 30
  main-set messages, with high confidence (0.96 for "clear the screen"). Checks:
  the prompt format was correct (Gemma's own turn markers), and Gemma says the same
  with the grammar turned off. Leaving out the few-shot example with "confused"
  in it didn't fix it (12 of 30, diagnostic only). It looks like Gemma uses the
  confused face as its own "I don't understand".
- *Neither model says `unknown` reliably:* 0 of 3 on the hard set for both. They
  pick some face instead.
- *The cached prompt isn't perfectly faithful for Gemma:* one of 4 messages got a
  different answer from a fresh start (Qwen: 0 of 4).
- *Memory was higher than estimated:* 907 / 1683 MB peak vs the 0.6 / 1.1 GB
  guessed in the plan.

**Confidence**
- The first live test asked "Did you mean ...?" for "make me a sandwich"
  (confidence 0.08). Now there are two thresholds: below 0.2 refuse as `unknown`,
  0.2-0.5 ask, above 0.5 act. "no", a new message, or 30 s of silence all close
  an open question.
- Compared four ways to turn token probabilities into one confidence: product,
  min, mean, and "decision" (only skill/face tokens, renormalized over what the
  grammar allowed). Separation (chance a right answer outranks a wrong one), Qwen:
  product 0.868, min 0.833, mean 0.922, decision 0.789. Kept **product** as the
  default: at the pre-chosen 0.2 / 0.5 it acted on a wrong answer 1 time in 45
  (mean: 27 in 45 at those thresholds).
- The low confidence on Qwen's correct "look sad and say oops" (0.019) came from
  one token: the model wanted to write "oops" without the `text:` label, and the
  grammar forced ` text` (raw probability 0.007, 0.54 among the allowed tokens).
  The "decision" method, built to ignore such slips, separated *worst*. The slips
  seem to be a useful warning sign rather than noise.
- The first threshold table counted every refused in-domain row as a loss, even
  when the model's answer was wrong. Fixed: now only a refused *right* answer counts
  as a loss.

**Board research** (details in `docs/board_notes.md`)
- **Top risk: installing llama.cpp on the UNO Q.** Board apps install packages from
  `python/requirements.txt` into the app's Docker container. PyPI has no prebuilt
  llama-cpp-python, so pip would have to compile it there, which is likely to
  fail (no compiler) or take very long on the A53 cores. A prebuilt ARM Linux
  version exists on the project's own index (`--extra-index-url
  https://abetlen.github.io/llama-cpp-python/whl/cpu`), but it may assume newer
  ARM instructions than the A53 has and crash with "Illegal instruction".
- **Fallback:** build llama.cpp's own `llama-server` program for the A53 (arm64
  Docker on the M1, `-DGGML_NATIVE=OFF`) and call it from Python. The same GGUF
  files, prompt and grammar work, and only `Translator.translate()` changes.

**Next:** test the install on the board first; then 1/2/4 threads and Q4_K_M vs
Q4_0 on the board; a fresh held-out test set (not written by me) to choose the
confidence thresholds fairly.

## 2026-11-26: Bug hunt: are the systematic errors bugs?

The run-1 errors looked too systematic to be model weakness (random second
steps, all 6 clear requests turned into faces, Gemma answering `face: confused`).
Run 1's results were saved unchanged in `docs/run1/` before anything was changed.
Diagnostics printed, at every step, the model's top tokens before the grammar
and among the tokens the grammar allowed.

**1. Stopping: not a bug.** Ending is allowed after every complete command
(the grammar marks the end token as allowed there). The models *choose* to go
on: after `text: Hi` in the professor's sentence, Qwen rated ` ;` 0.57 and
ending 0.36 among the allowed tokens. With no grammar at all, Qwen writes *three*
steps for that sentence (`text: Hi ; face: happy ; clear`).

**2. Tokens: not a bug.** `clear` (start of the answer) and ` clear` (after
` ; `) are both allowed tokens the model can produce. For "clear the screen",
Qwen's first token was `face` 0.70 vs `clear` 0.23, and after `face:` its own
top choice was ` unknown` (0.98), which isn't allowed. Gemma put 1.000 on `face`.
The models choose `face`; the grammar doesn't block `clear`.

**3. Prompt: correct, with one weakness.** Both models get the intended text
with their own turn markers as special tokens, and the refusal instruction says
"answer unknown" (it doesn't mention "confused"). Gemma's template has no system
role, so the instructions end up glued to the front of the first example's user
message. A diagnostic on 7 new messages (not in either test set) found that
moving the instructions to their own turn changed nothing (2/7 both ways), and
writing the examples as text inside the instructions didn't help either.
Gemma itself works: asked directly, it says "clear the screen" means "Blank
screen." Its `face: confused` habit is the model, not the prompt.

**Sanity test:** Qwen with no grammar on 10 easy main-set rows got 8 right. The
misses: "show the word hello on your face" → `face: hello` (the word "face" in the
message pulls it to the face skill; with the grammar it becomes `face: happy`)
and the three-step answer above. So the grammar isn't breaking Qwen, but it can
turn an obviously broken answer into a valid-looking wrong one.

**The real bug: answers depended on the previous message.** llama-cpp-python
reuses its work on whatever part of the prompt matches the previous call, and
that part changed with each previous message. The split changed llama.cpp's
arithmetic slightly, enough to flip close answers. Example: the professor's
sentence ended in `face: sleepy` in the evaluation but `face: happy` from a fresh
start (0.44 vs 0.47). Fix: the fixed start of the prompt (instructions +
examples) is read once at load, and every message now starts from exactly that
point. Checked: the same message after 4 different previous messages gives an
identical answer and confidence (to 6 decimals), for both models.

**Run 2 (after the fix only; nothing else changed):** 7 of 135 answers changed
(one Gemma answer became right: "send an email to my professor" → `unknown`).

| Method | Main (30) run 1 → run 2 | Hard (15) run 1 → run 2 |
|---|---|---|
| Keyword rules | 90.0% → 90.0% | 20.0% → 20.0% |
| Qwen2.5-0.5B | 46.7% → 46.7% | 26.7% → 26.7% |
| Gemma 3 1B | 26.7% → 26.7% | 13.3% → 20.0% |

Confidence separation for Qwen barely moved (product 0.868 → 0.873, mean 0.922 →
0.924, decision 0.789 → 0.769), so `product` at 0.2 / 0.5 stays the default (1
wrong action in 45). Conclusion: the systematic errors are mostly the models'
own choices, not bugs. The one bug affected reproducibility more than accuracy.

**My three guessed bugs were all wrong.** Before the checks I suspected (1) the
model couldn't stop after one command, (2) the grammar's `clear` didn't match the
model's tokens, and (3) the prompt was wrong or pushed the model toward
"confused". None of the three was a bug (details above). What the checks found
instead: the order-dependence bug in prompt reuse, plus two lessons about the
models themselves:
- Words in the message pull the model toward a skill name: "turn off your
  **face**" and "show the word hello on your **face**" both became `face:` answers.
- **The grammar can disguise a mistake.** With no grammar, Qwen wrote `face: hello`
  for "show the word hello on your face", an obviously broken answer. The grammar
  can't allow `hello` after `face:`, so it forced the nearest valid face and the
  answer became `face: happy`: valid-looking, confident, and wrong.

## 2026-11-26 (later): Dev set, prompt changes, rules-first mode (run 3)

**Dev set:** `tests/commands_dev.csv`, 17 rows: the 7 diagnostic messages from the
bug hunt (two replaced: "go blank" meant the same as the few-shot "go dark", and
"erase the display" was nearly the same as main-set "erase everything") plus 10 new
ones, including 2 "let me know when you're done" rows. All prompt changes are judged
on dev only. Rule, fixed before any results: keep a change only if Qwen + Gemma
together get more dev rows right.

| Prompt | Qwen | Gemma | Together | Kept? |
|---|---|---|---|---|
| as in run 2 | 8/17 | 4/17 | 12 | (start) |
| (a) `clear` = "make the screen blank" | 7/17 | 4/17 | 11 | no |
| (b) "the pet reports back by itself" + 1 example | 4/17 | 8/17 | 12 | no (tie) |

- (a) didn't fix a single clear row, so the "face in the description" idea was wrong.
- (b) split the models: Qwen copied the new example ("smile, and ping me once that's
  done" → `face: happy ; text: PARTY`) and turned three text requests into faces;
  Gemma started answering `unknown` to 3 of 4 out-of-domain rows. One added sentence
  and one example moved each model by 4 of 17 rows, in opposite directions: these
  small models are very sensitive to prompt wording.
- Neither change was kept, so the run-3 prompt is the same as run 2's.

**Rules-first mode** (`--rules-first`): the keyword rules try first and the model is
only asked when no rule matches. With `--no-llm` it gives keyword rules only, with no
model at all.

**Run 3** (main + hard, 3 runs). Qwen and Gemma gave exactly the same 135 answers as
run 2, so the prompt-reuse fix is reproducible.

| Method | Main (30) | Hard (15) | Refused out-of-domain (main / hard) |
|---|---|---|---|
| Keyword rules | 90.0% | 20.0% | 100% / 100% |
| Qwen2.5-0.5B | 46.7% | 26.7% | 40% / 0% |
| Gemma 3 1B | 26.7% | 20.0% | 20% / 33% |
| Rules first, then Qwen | 86.7% | 26.7% | 40% / 0% |

- Rules-first fixes 2 of the rules' 3 main-set misses ("yo put a smiley up", "mak a
  sadd face plz"), but loses the rules' perfect refusals: when no rule matches, Qwen
  answers out-of-domain messages with a command. With the thresholds (product,
  0.2 / 0.5) on the main set it acted right on 80% of rows, **wrongly on 0%**, asked on
  10%, and correctly refused 10%. On the hard set: 20% right, 6.7% wrong (the "nod off"
  trap, where a rule fires confidently), 26.7% asked.
- Timing: the laptop had a load average of 44-85 from another program during run 3,
  so run 3's speeds aren't comparable. Run 2's are the reference.
