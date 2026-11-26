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
import math
import time

import numpy as np

import settings
from skills import ARGUMENTS, MAX_STEPS, MAX_TEXT_CHARS, STEP_SEPARATOR, TEXT_CHARS, UNKNOWN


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
    """The GBNF grammar text. Example of what it produces:

        root    ::= "unknown" | command | command " ; " command
        command ::= cmd-text | cmd-face | cmd-clear
        cmd-text  ::= "text: " words
        cmd-face  ::= "face: " ("happy" | "sad" | "sleepy" | "dizzy" | "confused")
        cmd-clear ::= "clear"
        words ::= [first char, no space] [any text char]{0,39}

    GBNF basics: `a ::= b` defines rule a; "..." is exact text; | means "or";
    [...] is any one character from the set; {0,39} means 0 to 39 repeats.
    """
    rules = []
    names = []
    for skill, arg in ARGUMENTS.items():
        rule = f"cmd-{skill}"
        names.append(rule)
        if arg is None:                                   # e.g. clear
            rules.append(f"{rule} ::= {_gbnf_literal(skill)}")
        elif arg == "words":                              # e.g. text: <words>
            rules.append(f"{rule} ::= {_gbnf_literal(skill + ': ')} words")
        else:                                             # e.g. face: one of a list
            choices = " | ".join(_gbnf_literal(a) for a in arg)
            rules.append(f"{rule} ::= {_gbnf_literal(skill + ': ')} ({choices})")

    sep = _gbnf_literal(f" {STEP_SEPARATOR} ")
    # root: "unknown", or 1 to MAX_STEPS commands joined by " ; "
    options = [_gbnf_literal(UNKNOWN)] + [
        " ".join(["command"] + [sep + " command"] * (n - 1)) for n in range(1, MAX_STEPS + 1)
    ]
    first_chars = [c for c in TEXT_CHARS if c != " "]     # text can't start with a space
    lines = [
        "root ::= " + " | ".join(options),
        "command ::= " + " | ".join(names),
        *rules,
        f"words ::= {_gbnf_char_class(first_chars)} {_gbnf_char_class(TEXT_CHARS)}{{0,{MAX_TEXT_CHARS - 1}}}",
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# The prompt, also generated from the whitelist
# ---------------------------------------------------------------------------
def _describe_skills():
    """One line per skill, e.g. 'face: <name>  show a face: happy, sad, ...'."""
    lines = []
    for skill, arg in ARGUMENTS.items():
        if arg is None:
            lines.append(f"{skill}  (turn the face off)")
        elif arg == "words":
            lines.append(f"{skill}: <words>  (show up to {MAX_TEXT_CHARS} characters of text)")
        else:
            lines.append(f"{skill}: <name>  (show a face: {', '.join(arg)})")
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
# Two prompt changes were tried on the dev set and not kept (2026-11-26).
# tests/test_skills.py checks that every answer here is a valid command.
EXAMPLES = [
    ("let everyone know: BRB", "text: BRB"),
    ("i feel down, cry with me", "face: sad"),
    ("go dark", "clear"),
    ("spin until you're woozy", "face: dizzy"),
    ("look confused, then clear your face", "face: confused ; clear"),
    ("water my plants", UNKNOWN),
    ("what time is it?", UNKNOWN),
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
