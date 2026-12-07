"""Cue words: which word of the voice-over starts each animation step.

    ~/miniforge3/envs/manim/bin/python docs/video/cues.py      # print every cue with its time

Each scene (by class name) maps a step name, used in the scene code as self.cue("name"),
to a word of that scene's recording. "word#2" means the word's 2nd time in the recording.
The times come from docs/video/voice/words.json (local Whisper, transcribe_voice.py).
A step whose cue isn't listed runs right after the step before it, as in a normal render.
"end" is automatic: the scene's closing fade starts 0.2 s after the last word.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
WORDS_FILE = os.path.join(HERE, "voice", "words.json")
TAIL = 0.6                        # seconds kept after the last word when trimming (fit_voice.py)

# scene class -> (recording, {step: cue word})
CUES = {
    "Intro": ("scene1", {
        "matrix": "desk",            # "this is my desk pet": the pet's face
        "type": "like",              # "like drive forward two feet": the message is typed
        "think": "figures",          # "it figures out what to do": the thinking ring
        "caption": "language",       # "a small language model running right on the robot"
        "answer": "understanding",   # "that does the understanding": the command, the hop
    }),
    "NextToken": ("scene2", {
        "prompt": "reads",           # "it reads everything it's been given": rules, examples, message
        "count": "every#2",          # "every single time": 381 tokens, read in full
        "model": "then",             # "then it gives every possible next piece a chance"
        "chart": "chance",           # the chances for the first token
        "step1": "picks",            # "so it picks it, adds it to the answer": drive
        "step2": "repeats",          # "and repeats piece by piece": ":", "forward", " ", "2"
    }),
    "Tokens": ("scene3", {
        "chips": "tokens",           # "those pieces are called tokens"
        "ids": "150",                # "the model knows about 150,000 of them"
        "columns": "list",           # "a long list of numbers"
        "dims": "embedding",         # "that's called an embedding": 896 numbers
        "map": "mean",               # "these numbers actually mean something": the word map
        "fact": "close",             # closest neighbour in the same group: 20 of 20
        "numbers": "numbers#3",      # "numbers sit near numbers": that group lights up
        "units": "units",            # "units near units"
        "squashed": "squish",        # "squished down so we can see it"
    }),
    "Attention": ("scene4", {
        "cells": "context",          # "how each word gets context": the real grid
        "head": "real",              # "one real piece of my model": layer 9, head 8
        "what": "every",             # "every word looks at the word right before it"
        "row": "feet",               # "so feet...": the feet row
        "arrow": "two",              # "...looks at two": 94%
        "tiles": "my#2",             # "my model has hundreds of these": all 336 heads
        "count": "each#3",           # "each one learns a different job"
    }),
    "MLP": ("scene5", {
        "column": "word",            # "each word goes through": the 896 numbers of feet
        "grid": "small",             # "a small neural network": the 4,864 neurons
        "lit": "lights",             # "it lights up a big set of neurons"
        "strong": "one",             # "about one in seven here"
        "out": "seven",              # back to 896 numbers
        "layer": "attention#2",      # "attention plus this network..."
        "one_layer": "layer",        # "...is one layer"
        "stack": "stacks",           # "my model stacks 24 of them"
        "params": "half",            # "about half a billion numbers"
    }),
    "Softmax": ("scene6", {
        "compare": "gives",          # "the model gives every possible token..."
        "scores": "score",           # "...a score"
        "softmax": "softmax",        # "something called softmax"
        "chances": "turns",          # "softmax turns the scores into percentages"
        "gap": "slightly",           # "a slightly higher score ... a much bigger chance"
        "answer": "drive",           # "that's where drive gets its 61%"
    }),
    "Grammar": ("scene7", {
        "answer": "after",           # "after drive forward two": the answer so far
        "wants": "wanted",           # "it actually wanted to stop": the model's chances (<end> 80.3%)
        "rule": "grammar",           # "so I gave the model a grammar": the rule, 19 of 151,936
        "cross": "crossed",          # "feet and inch get crossed out"
        "winner": "winner",          # "ft ... becomes the clear winner": 9.4% -> 93.9%
        "done": "answer",            # "only ever give an answer my robot can actually run"
        "python": "code",            # "then my code turns two feet into centimeters ... 50"
    }),
    "Confidence": ("scene8", {
        "how": "confident",          # "how confident the model was": the rule
        "meter": "before",           # "before it acts": the meter
        "hello": "like",             # "like type hello": 0.80, acts
        "smiley": "asks",            # "it asks me first. Want me to?": 0.37
        "worn": "unsure#2",          # "if it's really unsure, it says no": 0.13
        "example": "example",        # "for our example": the product, 0.048
        "ft": "ft",                  # "wasn't very sure about ft": the marker
        "lesson": "valid",           # "even though the answer was valid..."
        "aside": "keyword",          # "...simple keyword rules first"
    }),
    "Credits": ("scene9", {}),
}


def norm(word):
    """Lowercase, without punctuation, so "Softmax." matches "softmax"."""
    return re.sub(r"[^a-z0-9']", "", word.lower().replace("’", "'"))


def resolve(cls, audio_seconds=None, words=None):
    """{step: seconds from the scene's start} for one scene, plus "end" if the audio length is known."""
    if cls not in CUES:
        return {}
    words = words or json.load(open(WORDS_FILE))
    rec, cues = CUES[cls]
    spoken = words[rec]
    times = {}
    for step, cue in cues.items():
        word, _, nth = cue.partition("#")
        hits = [w for w in spoken if norm(w["w"]) == norm(word)]
        n = int(nth or 1)
        if len(hits) < n:
            raise ValueError(f"{cls}: cue word {cue!r} for step {step!r} isn't in the recording")
        times[step] = hits[n - 1]["start"]
    if audio_seconds is not None:
        times["end"] = round(audio_seconds - TAIL + 0.2, 2)
    return times


def context(spoken, t, before=3, after=4):
    """The words around time t, with the cue word in capitals, for the cue list."""
    i = next(k for k, w in enumerate(spoken) if w["start"] == t)
    return " ".join(w["w"].upper() if k == i else w["w"]
                    for k, w in enumerate(spoken[max(0, i - before): i + after], max(0, i - before)))


if __name__ == "__main__":
    words = json.load(open(WORDS_FILE))
    for cls, (rec, cues) in CUES.items():
        print(f"\n{cls} ({rec})")
        for step, t in resolve(cls, words=words).items():
            print(f"  {t:5.1f} s  {step:10} ...{context(words[rec], t)}...")
