"""Word-level timestamps for the voice-over recordings, with a local Whisper model.

    ~/miniforge3/envs/manim/bin/python docs/video/transcribe_voice.py

Reads the trimmed recordings made by fit_voice.py (~/me193-video-media/voice/sceneN.wav, so the
times are seconds from the start of each scene) and writes docs/video/voice/words.json
(git-ignored with the recordings): for each scene, every word with its start and end time.
Runs offline after the one-time model download (faster-whisper, model "small.en", on the CPU).
"""
import json
import os

from faster_whisper import WhisperModel

HERE = os.path.dirname(os.path.abspath(__file__))
VOICE = os.path.expanduser("~/me193-video-media/voice")
OUT = os.path.join(HERE, "voice", "words.json")


def main():
    model = WhisperModel("small.en", device="cpu", compute_type="int8")
    out = {}
    for i in range(1, 10):
        segments, _ = model.transcribe(os.path.join(VOICE, f"scene{i}.wav"), word_timestamps=True,
                                       beam_size=5, language="en", vad_filter=False)
        words = [{"w": w.word.strip(), "start": round(w.start, 2), "end": round(w.end, 2)}
                 for s in segments for w in s.words]
        out[f"scene{i}"] = words
        print(f"\nscene{i}: " + " ".join(f"{w['w']}[{w['start']:.1f}]" for w in words))
    json.dump(out, open(OUT, "w"), indent=1)
    print("\nsaved", OUT)


if __name__ == "__main__":
    main()
