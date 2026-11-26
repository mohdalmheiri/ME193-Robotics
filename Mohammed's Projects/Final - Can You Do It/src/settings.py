"""Settings for the language-model step, in one place so they're easy to tune on the board.

Each of these can also be overridden from the command line:
    python src/pet.py --llm qwen --threads 2 --quant Q4_0 --confidence min --low 0.2 --high 0.5
    python tests/evaluate.py --threads 2 --quant Q4_0
"""

import os

# Folder for the big model files (ignored by git, see .gitignore)
MODELS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models")

# CPU threads llama.cpp may use. The UNO Q has 4 cores; MT2's first version
# used all 4 (389% CPU), so try 1, 2 and 4 on the board.
N_THREADS = 4

# 4-bit format of the model file: "Q4_K_M" (better quality) or "Q4_0" (simpler,
# often faster on ARM CPUs). Both are listed for each model below.
QUANT = "Q4_K_M"

# Confidence (0 to 1) is how sure the model was of the command it wrote,
# combined from its token probabilities by CONFIDENCE_METHOD ("product",
# "min" or "mean"; see llm.confidence). Then:
#   below LOW_THRESHOLD              -> treated as "unknown": confused face + polite refusal
#   LOW_THRESHOLD to HIGH_THRESHOLD  -> the pet asks "Did you mean ...?"
#   HIGH_THRESHOLD and above         -> the pet acts
# Compared in tests/evaluate.py (docs/confidence_methods.csv).
CONFIDENCE_METHOD = "product"
LOW_THRESHOLD = 0.2
HIGH_THRESHOLD = 0.5

# How long a "Did you mean ...?" question waits for "yes" before it's forgotten
PENDING_SECONDS = 30

# Working memory for one conversation, in tokens. The prompt is ~300-400
# tokens and an answer is under 40, so 1024 leaves room without wasting RAM.
N_CTX = 1024

MAX_ANSWER_TOKENS = 48      # two commands with long text fit in about 35 tokens

# The models to compare. Each comes from a Hugging Face repo that needs no login.
#   qwen:  Qwen2.5-0.5B-Instruct, official Qwen repo, Apache 2.0 license
#   gemma: Gemma 3 1B instruct, bartowski's copy of Google's model, Gemma Terms of Use
#          (Google's own GGUF repo needs a login + license click; same license either way)
MODELS = {
    "qwen": {
        "repo": "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
        "files": {"Q4_K_M": "qwen2.5-0.5b-instruct-q4_k_m.gguf",
                  "Q4_0": "qwen2.5-0.5b-instruct-q4_0.gguf"},
    },
    "gemma": {
        "repo": "bartowski/google_gemma-3-1b-it-GGUF",
        "files": {"Q4_K_M": "google_gemma-3-1b-it-Q4_K_M.gguf",
                  "Q4_0": "google_gemma-3-1b-it-Q4_0.gguf"},
    },
}


def model_path(name, quant=QUANT):
    """Where the GGUF file for model `name` in format `quant` lives on disk."""
    return os.path.join(MODELS_DIR, MODELS[name]["files"][quant])


def model_url(name, quant=QUANT):
    """Hugging Face's direct download address for that file."""
    repo = MODELS[name]["repo"]
    filename = MODELS[name]["files"][quant]
    return f"https://huggingface.co/{repo}/resolve/main/{filename}"
