"""The language-model step: plain English -> a pet command string (or "unknown").

    "yo put a smiley up"  ->  "face: happy"     (confidence 0.83, for example)

How it works:
  - llama.cpp (through llama-cpp-python) runs a small 4-bit GGUF model on the CPU.
  - A short prompt lists the commands and gives a few examples (few-shot).
  - A GBNF grammar, built from the whitelist in skills.py, decides which
    characters may come next at every step, so the model can ONLY write a
    valid command, two commands joined by " ; ", or "unknown".
  - Temperature 0: always take the most likely allowed token, so the same
    message always gets the same answer.
  - Confidence: built from the model's own probability for each token it
    wrote (before the grammar filtered them), combined by confidence() below.
    Very low -> treated as "unknown"; medium -> the pet asks "Did you
    mean ...?"; high -> it acts.

The output still goes through skills.run_command() in pet.py, so even with a
wrong answer the worst case is a polite refusal.
"""

import ctypes
import json
import math
import time

import numpy as np

import settings
from skills import (DESCRIPTIONS, MAX_STEPS, MAX_TEXT_CHARS, MODEL_ARGUMENTS, NEVER_AFTER,
                    STEP_SEPARATOR, TEXT_CHARS, UNKNOWN, Pattern)


# ---------------------------------------------------------------------------
# The grammar, generated from skills.ARGUMENTS
# ---------------------------------------------------------------------------
def _gbnf_literal(text):
    """Write `text` as a quoted GBNF string, escaping quotes and backslashes."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _gbnf_char_class(chars):
    """Write a set of characters as a GBNF class like [a-zA-Z0-9 .,!?]."""
    escaped = ""
    for ch in chars:
        if ch in "\\]-^":            # characters with a special meaning inside [...]
            escaped += "\\" + ch
        else:
            escaped += ch
    return "[" + escaped + "]"


def build_grammar():
    """The GBNF grammar text, for the skills the model may use. Example (before the IMU skills):

        root    ::= "unknown" | command | command " ; " command
        command ::= cmd-text | cmd-face | cmd-clear
        cmd-text  ::= "text: " words
        cmd-face  ::= "face: " ("happy" | "sad" | "sleepy" | "dizzy" | "confused")
        cmd-clear ::= "clear"
        words ::= [first char, no space] [any text char]{0,39}

    GBNF basics: `a ::= b` defines rule a; "..." is exact text; | means "or";
    [...] is any one character from the set; {0,39} means 0 to 39 repeats.

    Since 2026-12-03 a step in skills.NEVER_AFTER limits what may follow it, so
    the two-step part of root is split (face can't be followed by clear):
        ... | (cmd-text | cmd-clear | ...) " ; " command | cmd-face " ; " command-no-clear
        command-no-clear ::= cmd-text | cmd-face | ...   (every command except clear)
    """
    rules = []
    names = []
    for skill, arg in MODEL_ARGUMENTS.items():        # never the hidden skills
        rule = "cmd-" + skill.replace("_", "-")        # GBNF rule names can't contain "_"
        names.append(rule)
        if arg is None:                                   # e.g. clear
            rules.append(f"{rule} ::= {_gbnf_literal(skill)}")
        elif isinstance(arg, Pattern):                    # e.g. turn: left 45
            rules.append(f"{rule} ::= {_gbnf_literal(skill + ': ')} {arg.gbnf}")
        elif arg == "words":                              # e.g. text: <words>
            rules.append(f"{rule} ::= {_gbnf_literal(skill + ': ')} words")
        else:                                             # e.g. face: one of a list
            choices = " | ".join(_gbnf_literal(a) for a in arg)
            rules.append(f"{rule} ::= {_gbnf_literal(skill + ': ')} ({choices})")

    sep = _gbnf_literal(f" {STEP_SEPARATOR} ")
    skills = list(MODEL_ARGUMENTS)
    cmd = {skill: "cmd-" + skill.replace("_", "-") for skill in skills}
    after_rules = {}          # e.g. "command-no-clear ::= cmd-text | cmd-face | ..."

    def one_of(allowed):
        """A rule name for "any one command from `allowed`"."""
        if allowed == skills:
            return "command"
        name = "command-no-" + "-".join(cmd[s][4:] for s in skills if s not in allowed)
        after_rules[name] = f"{name} ::= " + " | ".join(cmd[s] for s in allowed)
        return name

    def bracket(expr):
        return f"({expr})" if "|" in expr else expr      # only needed when MAX_STEPS > 2

    def steps(n, allowed):
        """GBNF for exactly n commands joined by " ; ", the first one from `allowed`.
        A step in NEVER_AFTER (face) is followed only by steps it allows (not clear)."""
        if n == 1:
            return one_of(allowed)
        choices = []
        free = [s for s in allowed if s not in NEVER_AFTER]       # may be followed by anything
        if free:
            group = "command" if free == skills else "(" + " | ".join(cmd[s] for s in free) + ")"
            choices.append(f"{group} {sep} {bracket(steps(n - 1, skills))}")
        for s in allowed:
            if s in NEVER_AFTER:                                   # e.g. face: then not clear
                rest = [t for t in skills if t not in NEVER_AFTER[s]]
                choices.append(f"{cmd[s]} {sep} {bracket(steps(n - 1, rest))}")
        return " | ".join(choices)

    # root: "unknown", or 1 to MAX_STEPS commands joined by " ; "
    options = [_gbnf_literal(UNKNOWN)] + [steps(n, skills) for n in range(1, MAX_STEPS + 1)]
    first_chars = [c for c in TEXT_CHARS if c != " "]     # text can't start with a space
    lines = [
        "root ::= " + " | ".join(options),
        "command ::= " + " | ".join(names),
        *after_rules.values(),
        *rules,
        f"words ::= {_gbnf_char_class(first_chars)} {_gbnf_char_class(TEXT_CHARS)}{{0,{MAX_TEXT_CHARS - 1}}}",
        # a number for the moving skills: up to 3 digits, optional decimals (2, 45, 2.5)
        'num ::= [0-9] [0-9]? [0-9]? ("." [0-9] [0-9]?)?',
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# The prompt, also generated from the whitelist
# ---------------------------------------------------------------------------
def _describe_skills():
    """One line per skill the model may use, e.g. 'face: <name>  (show a face: happy, ...)'."""
    lines = []
    for skill, arg in MODEL_ARGUMENTS.items():
        if arg is None:
            usage = skill                          # e.g. "clear"
        elif isinstance(arg, Pattern):
            usage = f"{skill}: {arg.usage}"        # e.g. "turn: <left|right> [<degrees>]"
        elif arg == "words":
            usage = f"{skill}: <words>"            # e.g. "text: <words>"
        else:
            usage = f"{skill}: <name>"             # e.g. "face: <name>"
        lines.append(f"{usage}  ({DESCRIPTIONS[skill]})")
    return "\n".join(lines)


SYSTEM_PROMPT = (
    "You turn messages to a desk pet into pet commands.\n"
    "Commands:\n" + _describe_skills() + "\n"
    f'Use up to {MAX_STEPS} commands joined by " {STEP_SEPARATOR} ", in the order asked. '
    f"If the message asks for anything else, answer {UNKNOWN}. "
    "Answer with commands only."
)

# Few-shot examples (message, answer): 7 of them. They differ from the test
# rows (tests/commands*.csv) not just word for word but in meaning, so the
# test checks the model instead of copying. Three earlier examples were too
# close to test rows and were replaced (see docs/lab_log.md, 2026-11-25).
# Two prompt changes were tried on the dev set and not kept (2026-11-26), and
# neither were drive/turn examples (2026-12-02, a tie); see docs/dev/README.md.
# tests/test_skills.py checks that every answer here is a valid command.
EXAMPLES = [
    ("let everyone know: BRB", "text: BRB"),
    ("i feel down, cry with me", "face: sad"),
    ("go dark", "clear"),
    ("spin until you're woozy", "face: dizzy"),
    # Was "look confused, then clear your face" -> "face: confused ; clear", which
    # taught the model to wipe a face right after showing it (2026-12-03; the
    # grammar now forbids clear after face: skills.NEVER_AFTER)
    ("look confused, then tell me your mood", "face: confused ; report_mood"),
    ("water my plants", UNKNOWN),
    ("what time is it?", UNKNOWN),
    # The IMU skills (added 2026-11-26, kept after the dev-set check)
    ("are you upside down?", "report_imu"),
    ("what kind of day are you having?", "report_mood"),
]


def build_messages(message):
    """The chat sent to the model: system prompt, the examples as past turns, then the message."""
    chat = [{"role": "system", "content": SYSTEM_PROMPT}]
    for example, answer in EXAMPLES:
        chat.append({"role": "user", "content": example})
        chat.append({"role": "assistant", "content": answer})
    chat.append({"role": "user", "content": message})
    return chat


# ---------------------------------------------------------------------------
# Running the model
# ---------------------------------------------------------------------------
class Translator:
    """Loads one model and translates messages with it."""

    def __init__(self, name, quant=settings.QUANT, n_threads=settings.N_THREADS):
        # Imported here, not at the top, so the pet runs without llama-cpp-python
        # installed when the language model isn't used (--no-llm).
        import llama_cpp
        from llama_cpp import Llama, LlamaGrammar
        from llama_cpp.llama_chat_format import Jinja2ChatFormatter

        self._llama_cpp = llama_cpp      # low-level functions: grammar checker, end of answer
        self.name = name
        start = time.perf_counter()
        self.llm = Llama(
            model_path=settings.model_path(name, quant),
            n_ctx=settings.N_CTX,          # working memory, in tokens
            n_threads=n_threads,           # threads for writing the answer
            n_threads_batch=n_threads,     # threads for reading the prompt
            n_gpu_layers=0,                # CPU only, like the board
            verbose=False,                 # don't print llama.cpp's loading details
        )
        self.load_seconds = time.perf_counter() - start
        self.n_vocab = self.llm.n_vocab()  # how many different tokens the model knows

        # The grammar text is parsed once and reused for every message
        self.grammar_text = build_grammar()
        self.grammar = LlamaGrammar.from_string(self.grammar_text, verbose=False)
        # A reusable list of (token, score) for the grammar checker to filter
        from llama_cpp._internals import LlamaTokenDataArray
        self._candidates = LlamaTokenDataArray(n_vocab=self.n_vocab)

        # The chat template (how this model expects turns to be marked) is
        # stored inside the GGUF file. Use it to turn the chat into one string.
        meta = self.llm.metadata
        self.formatter = Jinja2ChatFormatter(
            template=meta["tokenizer.chat_template"],
            bos_token=self.llm._model.token_get_text(self.llm.token_bos()),
            eos_token=self.llm._model.token_get_text(self.llm.token_eos()),
        )

        # The fixed start of the prompt (instructions + examples) is the same
        # for every message. Read it once now, and start every message from
        # exactly this point (see translate). Without this, llama-cpp-python
        # reused however much happened to match the PREVIOUS message, which
        # changed the arithmetic slightly and could flip a close answer:
        # results depended on the order of the messages.
        a, b = self._prompt_tokens("A"), self._prompt_tokens("Z")   # two different messages
        self.prefix_len = next(i for i, (x, y) in enumerate(zip(a, b)) if x != y)
        self.llm.eval(a[: self.prefix_len])

    def _prompt_tokens(self, message):
        """The chat for `message` as model tokens, ending where the answer starts."""
        text = self.formatter(messages=build_messages(message)).prompt
        # special=True: turn markers like <start_of_turn> into their special tokens.
        # add_bos=False: the template already starts with the BOS token if needed.
        return self.llm.tokenize(text.encode("utf-8"), add_bos=False, special=True)

    def translate(self, message, every_token=False):
        """Returns (command string, token probabilities, seconds taken).

        Token probabilities are a dict:
          "raw":      the model's own probability for every token it wrote,
                      over ALL tokens it knows (before the grammar filtered them)
          "decision": for each decision token only (a skill name or a face
                      name), its probability among the tokens the grammar
                      ALLOWED at that point ("renormalized")
          "pieces":   the text of each token, for printing
        With every_token=True, also "allowed" (the renormalized probability of
        every token), "top" (the token the model itself liked best, before the
        grammar) and "is_decision" (slower; for tests/token_example.py).
        Turn them into one confidence number with confidence() below.
        """
        llama_cpp = self._llama_cpp
        vocab = self.llm._model.vocab
        start = time.perf_counter()
        tokens = self._prompt_tokens(message)
        answer_tokens = []
        info = {"raw": [], "decision": [], "pieces": [], "allowed": [], "top": [], "is_decision": []}

        # A private copy of the grammar checker, run alongside generation.
        # Each step it tells us which tokens were allowed, without changing
        # what the model picks. Freed at the end of this call.
        shadow = llama_cpp.llama_sampler_init_grammar(vocab, self.grammar_text.encode(), b"root")
        # Forget everything after the fixed prompt start (the previous message
        # and answer), so every message starts from the same saved state.
        self.llm.n_tokens = min(self.llm.n_tokens, self.prefix_len)
        try:
            # generate() feeds the prompt, then yields one chosen token at a time.
            # It sees that the first prefix_len tokens are already done and only
            # reads the new message: fast, and the same for every message.
            for token in self.llm.generate(tokens, temp=0.0, grammar=self.grammar):
                # The model's raw scores for every possible next token, from which
                # `token` was just chosen. get_logits_ith(-1) reads them from
                # llama.cpp's last step. (llm.scores would need logits_all=True,
                # which keeps scores for every position: hundreds of MB with
                # Gemma's 262k-token vocabulary.)
                pointer = self.llm._ctx.get_logits_ith(-1)
                logits = np.ctypeslib.as_array(pointer, shape=(self.n_vocab,))
                info["raw"].append(_probability_of(logits, token))
                piece = self.llm.detokenize([token]).decode("utf-8", errors="replace")
                info["pieces"].append(piece)

                so_far = self.llm.detokenize(answer_tokens).decode("utf-8", errors="replace")
                decision = _is_decision_point(so_far)
                if decision or every_token:
                    allowed_p = self._allowed_probability(shadow, logits, token)
                    if decision:
                        info["decision"].append(allowed_p)
                    if every_token:
                        info["allowed"].append(allowed_p)
                        favourite = int(np.argmax(logits))
                        info["top"].append(self.llm.detokenize([favourite]).decode("utf-8", errors="replace"))
                        info["is_decision"].append(decision)

                if llama_cpp.llama_vocab_is_eog(vocab, token):
                    break                               # end-of-answer token: done
                llama_cpp.llama_sampler_accept(shadow, token)   # move the checker forward
                answer_tokens.append(token)
                if len(answer_tokens) >= settings.MAX_ANSWER_TOKENS:
                    break
        finally:
            llama_cpp.llama_sampler_free(shadow)
        text = self.llm.detokenize(answer_tokens).decode("utf-8", errors="replace").strip()
        return text, info, time.perf_counter() - start

    def _allowed_probability(self, shadow, logits, token):
        """Probability of `token` among only the tokens the grammar allows now.

        1. copy the model's scores into llama.cpp's candidate list
        2. the grammar checker marks every forbidden token's score as -infinity
        3. softmax over what's left: forbidden tokens get probability 0, and
           the allowed ones share all of the probability
        """
        self._candidates.copy_logits(logits)
        self._llama_cpp.llama_sampler_apply(shadow, ctypes.byref(self._candidates.candidates))
        data = self._candidates.candidates_data
        scores = np.asarray(data.logit[: self._candidates.candidates.size], dtype=np.float64)
        ids = np.asarray(data.id[: self._candidates.candidates.size])
        allowed = np.isfinite(scores)                   # forbidden tokens are -inf
        top = scores[allowed].max()
        weights = np.where(allowed, np.exp(scores - top), 0.0)
        return float(weights[ids == token].sum() / weights.sum())


def _is_decision_point(so_far):
    """True if the next token chooses a skill name or a face name.

    so_far is the answer text written before this token. A skill name starts a
    step (at the very beginning, or right after ";"); a face name comes right
    after "face:". Everything else (":", " ;", labels being finished, copied
    text after "text:") is skipped.
    """
    step = so_far.split(STEP_SEPARATOR)[-1].lstrip()   # the step being written now
    if step == "":
        return True                                     # about to choose a skill (or "unknown")
    return step.lower().rstrip() == "face:"             # about to choose a face


def _probability_of(logits, token):
    """Probability of `token` from the model's raw scores (softmax).

    Done in logs (a "logprob") so huge scores can't overflow, then turned back
    into a normal probability between 0 and 1.
    """
    logits = np.asarray(logits, dtype=np.float64)
    top = logits.max()                                  # subtract the max to avoid overflow
    logprob = logits[token] - top - math.log(np.exp(logits - top).sum())
    return float(math.exp(logprob))


# How to turn the token probabilities of one answer into one confidence number.
#   product:  chance of the whole answer (all raw token probabilities multiplied);
#             longer answers always score lower, just for being longer
#   min:      the least sure raw token (the weakest link); length doesn't matter
#   mean:     the average raw token; length doesn't matter, but one shaky token
#             is diluted by many sure ones
#   decision: only the skill-name and face-name tokens, each renormalized over
#             the tokens the grammar allowed; the weakest of those choices.
#             Formatting the grammar forces, and copied text, don't count.
CONFIDENCE_METHODS = ("product", "min", "mean", "decision")


def confidence(probs, method=None):
    """One confidence number (0 to 1) from an answer's token probabilities
    (the dict that Translator.translate returns)."""
    method = method or settings.CONFIDENCE_METHOD
    raw = probs["raw"]
    if not raw:
        return 0.0
    if method == "product":
        return math.prod(raw)
    if method == "min":
        return min(raw)
    if method == "mean":
        return sum(raw) / len(raw)
    if method == "decision":
        return min(probs["decision"]) if probs["decision"] else 0.0
    raise ValueError(f"unknown confidence method {method!r}")


# ---------------------------------------------------------------------------
# The board fallback: the same job through llama.cpp's own llama-server
# ---------------------------------------------------------------------------
class ServerTranslator:
    """Translates like Translator, but through llama.cpp's llama-server program.

    For the board, in case the llama-cpp-python package won't install there:
    llama-server is a single program built from llama.cpp. This class starts
    it in the background, then sends it each message over a local web
    connection (127.0.0.1, so nothing leaves the board) with the same prompt
    and the same grammar.

    Differences from Translator (checked on the laptop, 2026-11-26):
      - The server reports each token's probability BEFORE the grammar filter
        (its default), the same as Translator's "raw" ones, so product / min /
        mean work the same. Its other option (post_sampling_probs) reports
        after the whole sampling chain, which at temperature 0 is always 1.0.
        So "decision" here uses the raw probabilities of the decision tokens,
        not the renormalized ones.
      - The chat template is applied by the server (/apply-template).
      - Order independence (the same fix as Translator): before each message,
        a request with only the fixed start of the prompt (instructions +
        examples) and n_predict 0 trims the server's cache back to exactly
        that start. So every message is read from the same state, whatever
        came before it.
    """

    def __init__(self, name, quant=settings.QUANT, n_threads=settings.N_THREADS):
        import subprocess
        import urllib.request
        self.name = name
        self._urlopen = urllib.request.urlopen
        self._Request = urllib.request.Request
        self.url = f"http://127.0.0.1:{settings.SERVER_PORT}"
        self.grammar_text = build_grammar()
        start = time.perf_counter()
        self.process = subprocess.Popen(
            [settings.LLAMA_SERVER, "-m", settings.model_path(name, quant),
             "--host", "127.0.0.1", "--port", str(settings.SERVER_PORT),
             "-t", str(n_threads), "-c", str(settings.N_CTX)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)   # its log is long
        # Wait until the server says it's ready (or gave up)
        while True:
            if self.process.poll() is not None:
                raise RuntimeError(f"llama-server exited with code {self.process.returncode}")
            try:
                if self._get("/health").get("status") == "ok":
                    break
            except OSError:
                pass                                    # not listening yet
            if time.perf_counter() - start > settings.SERVER_START_TIMEOUT_S:
                self.close()
                raise RuntimeError("llama-server didn't start in time")
            time.sleep(0.5)
        # The fixed start of the prompt, as text: what two different messages
        # share, cut just after the last example's end-of-turn line, so it ends
        # right before a special turn marker and splits into tokens exactly as
        # it does inside the full prompt.
        a = self._post("/apply-template", {"messages": build_messages("A")})["prompt"]
        b = self._post("/apply-template", {"messages": build_messages("Z")})["prompt"]
        common = a[:next(i for i, (x, y) in enumerate(zip(a, b)) if x != y)]
        self.prefix_prompt = common[:common.rstrip("\n").rfind("\n") + 1]
        self._reset_to_prefix()                        # read the fixed start once now
        self.load_seconds = time.perf_counter() - start

    def _reset_to_prefix(self):
        """Trim the server's cache back to the fixed prompt start (0 new tokens)."""
        self._post("/completion", {"prompt": self.prefix_prompt, "n_predict": 0, "cache_prompt": True})

    def _get(self, path):
        with self._urlopen(self.url + path, timeout=5) as r:
            return json.load(r)

    def _post(self, path, body):
        request = self._Request(self.url + path, data=json.dumps(body).encode(),
                                headers={"Content-Type": "application/json"})
        with self._urlopen(request, timeout=120) as r:
            return json.load(r)

    def translate(self, message, every_token=False):
        """Returns (command string, token probabilities, seconds), like Translator."""
        start = time.perf_counter()
        prompt = self._post("/apply-template", {"messages": build_messages(message)})["prompt"]
        self._reset_to_prefix()                        # same starting state for every message
        reply = self._post("/completion", {
            "prompt": prompt,
            "grammar": self.grammar_text,
            "temperature": 0,                          # always the most likely allowed token
            "n_predict": settings.MAX_ANSWER_TOKENS,
            "n_probs": 1,                              # report each token's probability
            "cache_prompt": True,                      # reuse its work on the prompt's start
        })
        info = {"raw": [], "decision": [], "pieces": []}
        so_far = ""
        for t in reply.get("completion_probabilities", []):
            p = math.exp(t["logprob"]) if "logprob" in t else t.get("prob", 0.0)
            info["raw"].append(p)
            info["pieces"].append(t.get("token", ""))
            if _is_decision_point(so_far):
                info["decision"].append(p)             # raw, not renormalized (see above)
            so_far += t.get("token", "")
        return reply["content"].strip(), info, time.perf_counter() - start

    def close(self):
        """Stop the server program."""
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=10)
