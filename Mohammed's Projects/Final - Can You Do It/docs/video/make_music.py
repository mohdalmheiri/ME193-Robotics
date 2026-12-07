"""Background music for the video: an original track synthesized in code (no samples).

    ~/miniforge3/envs/manim/bin/python docs/video/make_music.py              # full length (215 s)
    ~/miniforge3/envs/manim/bin/python docs/video/make_music.py --seconds 25 --out sample.wav

Calm, warm, a bit playful: a soft synth pad, a plucked arpeggio and a gentle bell melody over
the loop C - G - Am - F at 72 beats per minute, no drums. Everything is made from sine waves:
  - pad: each note is a stack of harmonics (quieter the higher they go, which sounds warm),
    played twice, slightly out of tune left and right (a chorus, which sounds wide); slow
    fade-in and fade-out per chord so chords blend into each other
  - pluck: harmonics that die away quickly, the higher ones faster (like a plucked string)
  - bell: FM synthesis (one sine wobbling another's phase), the wobble fading as the note rings
  - reverb: the mix convolved with 2.6 s of decaying random noise (a made-up room)
Writes docs/video/music/desk_pet_theme.wav (48 kHz stereo, 16-bit; not in git).
"""
import argparse
import os
import wave

import numpy as np
from scipy.signal import fftconvolve

HERE = os.path.dirname(os.path.abspath(__file__))
RATE = 48000
BPM = 72
BEAT = 60 / BPM                  # 0.833 s
BAR = 4 * BEAT                   # 3.33 s, one chord per bar
SEED = 193                       # the reverb's noise; fixed, so the track is the same every run

NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def hz(name):
    """"E5" -> its frequency (A4 = 440 Hz)."""
    midi = 12 * (int(name[-1]) + 1) + NOTE[name[0]]
    return 440.0 * 2 ** ((midi - 69) / 12)


CHORDS = [("C3", ["C4", "E4", "G4"]), ("G2", ["B3", "D4", "G4"]),     # C, G
          ("A2", ["A3", "C4", "E4"]), ("F2", ["A3", "C4", "F4"])]     # Am, F
ARP = {0: ["C5", "E5", "G5", "C6"], 1: ["B4", "D5", "G5", "B5"],      # chord tones, low to high
       2: ["A4", "C5", "E5", "A5"], 3: ["A4", "C5", "F5", "A5"]}
ARP_ORDER = [0, 1, 2, 3, 2, 1, 2, 3]                                   # eighth notes in a bar
# 8 bars of melody (two chord loops): (note, beats)
MELODY = [[("G5", 1), ("E5", 1), ("G5", 1), ("A5", 1)],
          [("G5", 2), ("D5", 1), ("E5", 1)],
          [("E5", 1), ("C5", 1), ("E5", 1), ("G5", 1)],
          [("F5", 3), ("E5", 1)],
          [("G5", 1), ("E5", 1), ("G5", 1), ("C6", 1)],
          [("B5", 2), ("A5", 1), ("G5", 1)],
          [("A5", 1), ("G5", 1), ("E5", 1), ("D5", 1)],
          [("C5", 4)]]


def section(bar):
    """Which parts play in a bar: (arpeggio, melody). A pad-only intro, then a 32-bar plan
    that brings the arpeggio and melody in and out so the loop doesn't get tiring."""
    if bar < 4:
        return False, False
    k = (bar - 4) % 32
    if k < 8:
        return True, False       # pad + arpeggio
    if k < 16:
        return True, True        # + melody
    if k < 24:
        return True, False       # arpeggio again (quarter notes, sparser)
    return False, True           # pad + melody only


def env(n, attack, release):
    """A note's volume shape: rise over `attack` s, fall over the last `release` s."""
    e = np.ones(n)
    a, r = min(n, int(attack * RATE)), min(n, int(release * RATE))
    e[:a] = np.linspace(0, 1, a) ** 2
    e[n - r:] *= np.linspace(1, 0, r) ** 2
    return e


def pad_note(f, seconds, detune_cents):
    t = np.arange(int(seconds * RATE)) / RATE
    f = f * 2 ** (detune_cents / 1200)
    wobble = 1 + 0.0015 * np.sin(2 * np.pi * 0.25 * t)            # a slow, slight vibrato
    out = sum(np.sin(2 * np.pi * f * n * wobble * t) / n ** 1.8 for n in range(1, 7))
    return out


def pluck(f, seconds=1.6):
    t = np.arange(int(seconds * RATE)) / RATE
    out = sum(np.sin(2 * np.pi * f * n * t) * np.exp(-t * (2.2 + 1.8 * n)) / n for n in range(1, 6))
    return out * env(len(t), 0.008, 0.05)              # 8 ms attack: soft, no click


def bell(f, seconds):
    t = np.arange(int((seconds + 1.2) * RATE)) / RATE              # rings on a little after the note
    index = 1.2 * np.exp(-t * 2.5) + 0.15                           # FM wobble, fading
    out = np.sin(2 * np.pi * f * t + index * np.sin(2 * np.pi * f * t))
    return out * np.exp(-t * 1.1) * env(len(t), 0.012, 0.3)


def add(track, sound, start, gain, pan=0.0):
    """Mix a mono sound into the stereo track at `start` s; pan -1 (left) .. 1 (right)."""
    i = int(start * RATE)
    if i >= track.shape[1]:
        return
    sound = sound[: track.shape[1] - i]
    track[0, i: i + len(sound)] += sound * gain * np.sqrt((1 - pan) / 2)
    track[1, i: i + len(sound)] += sound * gain * np.sqrt((1 + pan) / 2)


def reverb(track, seconds=2.6, wet=0.22):
    """A made-up room: convolve with decaying, slightly darkened random noise (different left/right)."""
    rng = np.random.default_rng(SEED)
    n = int(seconds * RATE)
    t = np.arange(n) / RATE
    out = np.empty_like(track)
    for ch in range(2):
        ir = rng.standard_normal(n) * np.exp(-t * 3.0)
        ir = np.convolve(ir, np.ones(8) / 8, mode="same")          # darker: soften the highs
        ir /= np.sqrt(np.sum(ir ** 2))
        out[ch] = fftconvolve(track[ch], ir)[: track.shape[1]]
    return (1 - wet) * track + wet * out


def make(seconds):
    n = int(seconds * RATE)
    track = np.zeros((2, n))
    bars = int(np.ceil(seconds / BAR)) + 1
    for bar in range(bars):
        start = bar * BAR
        root, triad = CHORDS[bar % 4]
        # the pad: overlaps the next chord by a second so the chords blend
        for name in [root] + triad:
            for detune, pan in [(-4, -0.6), (4, 0.6)]:
                note = pad_note(hz(name), BAR + 1.2, detune) * env(int((BAR + 1.2) * RATE), 0.9, 1.4)
                add(track, note, start, 0.05 if name == root else 0.035, pan)
        arp_on, melody_on = section(bar)
        if arp_on:
            sparse = (bar - 4) % 32 >= 16                           # quarter notes in the second arp part
            step = BEAT if sparse else BEAT / 2
            for k in range(4 if sparse else 8):
                name = ARP[bar % 4][ARP_ORDER[k * 2 if sparse else k]]
                add(track, pluck(hz(name)), start + k * step, 0.11 if k % 2 == 0 else 0.08,
                    pan=0.35 * np.sin(k))
        if melody_on:
            beat = 0
            for name, beats in MELODY[(bar - 4) % 8]:
                add(track, bell(hz(name), beats * BEAT), start + beat * BEAT, 0.09, pan=-0.15)
                beat += beats
    track = reverb(track)
    fade_in, fade_out = min(3.0, seconds / 4), min(3.0, seconds / 4)
    track[:, : int(fade_in * RATE)] *= np.linspace(0, 1, int(fade_in * RATE))
    track[:, n - int(fade_out * RATE):] *= np.linspace(1, 0, int(fade_out * RATE)) ** 1.5
    return track / np.abs(track).max() * 0.8                      # peak at 80% (headroom for mixing)


def save(track, path):
    pcm = (np.clip(track, -1, 1) * 32767).astype(np.int16).T
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=float, default=215.0, help="length (default: the whole video)")
    parser.add_argument("--start-bar", type=int, default=0, help="for samples: start this many bars in")
    parser.add_argument("--out", default=os.path.join(HERE, "music", "desk_pet_theme.wav"))
    args = parser.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    skip = args.start_bar * BAR
    track = make(args.seconds + skip)[:, int(skip * RATE):]
    if skip:                                                       # a sample: its own short fade-in
        k = int(1.5 * RATE)
        track[:, :k] *= np.linspace(0, 1, k)
    save(track, args.out)
    print(f"saved {args.out} ({track.shape[1] / RATE:.1f} s)")


if __name__ == "__main__":
    main()
