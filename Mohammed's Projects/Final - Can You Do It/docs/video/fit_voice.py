"""Time each scene to its voice-over recording (cue words) and render the full video.

    ~/miniforge3/envs/manim/bin/python docs/video/fit_voice.py --check      # timing check only, no video
    ~/miniforge3/envs/manim/bin/python docs/video/fit_voice.py --preview    # 480p
    ~/miniforge3/envs/manim/bin/python docs/video/fit_voice.py              # final 1080p
    ~/miniforge3/envs/manim/bin/python docs/video/fit_voice.py --join-only  # only join the rendered scenes again
    ~/miniforge3/envs/manim/bin/python docs/video/fit_voice.py --remix      # only mix the music again

Steps:
  1. Trim each recording (docs/video/voice/sceneN.m4a, not in git) to 0.4 s before the first
     word and 0.6 s after the last one, saved as WAV outside the repo (Manim's sound mixer reads
     WAV, and the repo path's apostrophe breaks Manim's file handling). The originals are untouched.
  2. Word times: docs/video/voice/words.json (transcribe_voice.py, local Whisper); cue words:
     cues.py. Each self.cue("name") in a scene waits for its word (FittedScene in scenes/common.py).
  3. Render the title card (no voice) and the nine scenes with their recordings.
  4. Cut the opening from Mohammed's robot clips (docs/video/clips/, not in git): the drive
     toward the camera, then the thinking ring and HELLO, with hard cuts (OPENING below).
  5. Join everything with ffmpeg: the opening crossfades into the title card, then the scenes
     follow (each scene's audio padded with silence to its video's length).
  6. Mix in the background music (make_music.py, made to the video's exact length), ducked
     under the voice: docs/video/renders/desk_pet_transformer_<1080p|preview>.mp4 (git-ignored).
"""
import json
import os
import subprocess
import sys
import wave

import av
import numpy as np

import make_music

HERE = os.path.dirname(os.path.abspath(__file__))
SCENES_DIR = os.path.join(HERE, "scenes")
FIT_FILE = os.path.join(HERE, "fit.json")
WORDS_FILE = os.path.join(HERE, "voice", "words.json")
MEDIA = os.path.expanduser("~/me193-video-media")      # outside the repo (no apostrophe)
BIN = os.path.expanduser("~/miniforge3/envs/manim/bin")
TITLE = ("scene0_title", "Title")                       # no voice
SCENES = [("scene1_intro", "Intro"), ("scene2_next_token", "NextToken"), ("scene3_tokens", "Tokens"),
          ("scene4_attention", "Attention"), ("scene5_mlp", "MLP"), ("scene6_softmax", "Softmax"),
          ("scene7_grammar", "Grammar"), ("scene8_confidence", "Confidence"), ("scene9_credits", "Credits")]
LEAD, TAIL = 0.4, 0.6            # seconds kept before the first word and after the last
CLIPS = os.path.join(HERE, "clips")
# The opening: (clip, start s, end s, speed). The clips have no sound track.
OPENING = [
    ("IMG_1334.mov", 11.0, 13.9, 1.0),     # drives toward the camera, ends on the close-up happy face
    ("IMG_1338.mov", 10.6, 12.4, 1.5),     # the real thinking ring (while the model runs)
    ("IMG_1338.mov", 14.45, 17.25, 1.25),  # HELLO scrolls
]
FADE = 0.4                       # crossfade from the opening into the title card (s)
MUSIC_GAIN = 0.6                 # music level where nobody speaks (about -4 dB from the track)
DUCK_DB = 22                     # how far the music drops under the voice


def trim(src, dst):
    """Cut the silence at both ends of a recording; returns the new length in seconds."""
    c = av.open(src)
    rate = c.streams.audio[0].rate
    x = np.concatenate([f.to_ndarray() for f in c.decode(audio=0)], axis=1)    # channels x samples (float)
    mono = x.mean(axis=0)
    win = rate // 50                                                            # 20 ms windows
    rms = np.sqrt(np.mean(mono[: len(mono) // win * win].reshape(-1, win) ** 2, axis=1))
    loud = np.where(rms > 0.1 * rms.max())[0]                                   # windows with speech
    start = max(0, int((loud[0] * 0.02 - LEAD) * rate))
    end = min(x.shape[1], int(((loud[-1] + 1) * 0.02 + TAIL) * rate))
    pcm = (np.clip(x[:, start:end], -1, 1) * 32767).astype(np.int16).T          # samples x channels
    with wave.open(dst, "wb") as w:
        w.setnchannels(pcm.shape[1]); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return (end - start) / rate


def manim(module, cls, quality, env_extra, dry=False):
    env = dict(os.environ, **env_extra)
    cmd = [os.path.join(BIN, "manim"), quality, "--media_dir", MEDIA, f"{module}.py", cls]
    if dry:
        cmd.insert(1, "--dry_run")
    r = subprocess.run(cmd, cwd=SCENES_DIR, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"manim failed for {cls}:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")


def output(preview, stage=""):
    """The finished video, or (stage="voice") the joined video before the music is mixed in."""
    name = f"desk_pet_transformer_{'preview' if preview else '1080p'}{'_' + stage if stage else ''}.mp4"
    return os.path.join(HERE, "renders", name)


def speech_gain(voice, rate, frame=0.02):
    """The music's volume over time: MUSIC_GAIN where nobody speaks, DUCK_DB lower under the voice.
    Speech = 20 ms frames louder than 10% of the loudest; gaps under 1.5 s count as speech (so the
    music doesn't pump between sentences); it starts dropping 0.25 s before the voice, falls over
    about 0.15 s and comes back over about 0.8 s."""
    win = int(frame * rate)
    n = len(voice) // win
    rms = np.sqrt(np.mean(voice[: n * win].reshape(n, win) ** 2, axis=1))
    speech = rms > 0.1 * rms.max()
    idx = np.where(speech)[0]
    for a, b in zip(idx[:-1], idx[1:]):                     # fill short gaps
        if 1 < b - a <= int(1.5 / frame):
            speech[a:b] = True
    lead = int(0.25 / frame)
    speech = speech | np.concatenate([speech[lead:], np.zeros(lead, bool)])   # start early
    target = np.where(speech, MUSIC_GAIN * 10 ** (-DUCK_DB / 20), MUSIC_GAIN)
    gain, g = np.empty(n), MUSIC_GAIN
    down, up = 1 - np.exp(-frame / 0.15), 1 - np.exp(-frame / 0.8)
    for i, t in enumerate(target):                          # smooth: quick down, slow up
        g += (t - g) * (down if t < g else up)
        gain[i] = g
    per_sample = np.interp(np.arange(len(voice)), np.arange(n) * win + win / 2, gain)
    return per_sample, speech.mean()


def mix_music(video, out):
    """Make the music to the video's length, duck it under the voice, and put the mix on the video."""
    c = av.open(video)
    rate = c.streams.audio[0].rate
    voice = np.concatenate([f.to_ndarray() for f in c.decode(audio=0)], axis=1)      # channels x samples
    if voice.shape[0] == 1:
        voice = np.vstack([voice, voice])
    seconds = voice.shape[1] / rate
    music = make_music.make(seconds)                       # 48 kHz stereo, peak 0.8
    music = music[:, : voice.shape[1]]
    if music.shape[1] < voice.shape[1]:
        music = np.pad(music, ((0, 0), (0, voice.shape[1] - music.shape[1])))
    os.makedirs(os.path.join(HERE, "music"), exist_ok=True)
    make_music.save(music, os.path.join(HERE, "music", "desk_pet_theme.wav"))
    gain, share = speech_gain(voice.mean(axis=0), rate)
    mix = voice + music * gain
    peak = np.abs(mix).max()
    if peak > 0.98:                                        # never clip
        mix *= 0.98 / peak
    wav = os.path.join(MEDIA, "mix.wav")
    make_music.save(mix, wav)
    subprocess.run([os.path.join(BIN, "ffmpeg"), "-y", "-loglevel", "error", "-i", video, "-i", wav,
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", "-shortest", out], check=True)
    print(f"music mixed in: {seconds:.1f} s, voice ducks it {share:.0%} of the time -> {out}")


def main():
    preview, check = "--preview" in sys.argv, "--check" in sys.argv
    quality, folder = ("-ql", "480p15") if preview else ("-qh", "1080p60")
    parts = [os.path.join(MEDIA, "videos", m, folder, f"{c}.mp4") for m, c in [TITLE] + SCENES]
    if "--remix" in sys.argv:                             # the joined video with the voice is kept
        return mix_music(output(preview, "voice"), output(preview))
    if "--join-only" in sys.argv:
        join(build_opening(parts[0], folder), parts, output(preview, "voice"))
        return mix_music(output(preview, "voice"), output(preview))

    # 1. trim the recordings
    os.makedirs(os.path.join(MEDIA, "voice"), exist_ok=True)
    fits = {}
    for i, (module, cls) in enumerate(SCENES, 1):
        wav = os.path.join(MEDIA, "voice", f"scene{i}.wav")
        fits[cls] = {"audio": wav, "voice": round(trim(os.path.join(HERE, "voice", f"scene{i}.m4a"), wav), 3)}
    json.dump(fits, open(FIT_FILE, "w"), indent=1)

    # 2. word times (once; run transcribe_voice.py again after re-recording)
    if not os.path.exists(WORDS_FILE):
        subprocess.run([os.path.join(BIN, "python"), os.path.join(HERE, "transcribe_voice.py")], check=True)

    # 3. timing check (dry run) or render
    for module, cls in [TITLE] + SCENES:
        manim(module, cls, quality, {"FIT": "1", "FIT_DRY": "1" if check else "0"}, dry=check)
    fits = json.load(open(FIT_FILE))
    total = 0.0
    for module, cls in SCENES:
        f = fits[cls]
        total += f["length"]
        late = ", ".join(f"{k} +{v:.2f} s" for k, v in f["late"].items()) or "none"
        print(f"{cls:11} voice {f['voice']:5.1f} s  scene {f['length']:5.1f} s  late cues: {late}")
    print(f"scenes 1-9: {total:.1f} s, plus the title card")
    if not check:
        join(build_opening(parts[0], folder), parts, output(preview, "voice"))
        mix_music(output(preview, "voice"), output(preview))


def length(path):
    c = av.open(path); v = c.streams.video[0]
    return v.frames / float(v.average_rate)


def build_opening(like, folder):
    """Cut the opening from the robot clips (OPENING), at the size and frame rate of `like`
    (the rendered title card), with hard cuts between the shots. No sound."""
    v = av.open(like).streams.video[0]
    w, h, fps = v.codec_context.width, v.codec_context.height, v.average_rate
    out = os.path.join(MEDIA, f"opening_{folder}.mp4")
    files = sorted({clip for clip, *_ in OPENING})
    inputs = sum([["-i", os.path.join(CLIPS, f)] for f in files], [])
    uses = {f: [k for k, (clip, *_) in enumerate(OPENING) if clip == f] for f in files}
    filters = [f"[{i}:v]split={len(uses[f])}" + "".join(f"[in{k}]" for k in uses[f])
               for i, f in enumerate(files)]
    for k, (clip, start, end, speed) in enumerate(OPENING):
        filters.append(f"[in{k}]trim=start={start}:end={end},setpts=(PTS-STARTPTS)/{speed},"
                       f"fps={fps},scale={w}:{h}:flags=lanczos,setsar=1,format=yuv420p[s{k}]")
    graph = ";".join(filters) + ";" + "".join(f"[s{k}]" for k in range(len(OPENING))) + \
        f"concat=n={len(OPENING)}:v=1:a=0[v]"
    subprocess.run([os.path.join(BIN, "ffmpeg"), "-y", "-loglevel", "error", *inputs, "-filter_complex", graph,
                    "-map", "[v]", "-an", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", out], check=True)
    print(f"opening: {length(out):.2f} s")
    return out


def join(opening, parts, out):
    """Join the opening, the title card and the scenes into one video. The opening crossfades
    into the title card (FADE s); the rest follow with plain cuts. Each scene's audio is padded
    with silence (or cut) to exactly its video's length first, so the voice can't drift from the
    picture; the opening and the title card get silence."""
    fps = av.open(parts[0]).streams.video[0].average_rate
    norm = f"fps={fps},settb=AVTB,format=yuv420p"            # same frame rate and time base everywhere
    inputs = ["-i", opening] + sum([["-i", p] for p in parts], [])
    open_s, title_s = length(opening), length(parts[0])
    filters = [f"[0:v]{norm}[o]", f"[1:v]{norm}[t]",
               f"[o][t]xfade=transition=fade:duration={FADE}:offset={open_s - FADE:.4f}[v0]",
               f"anullsrc=r=48000:cl=stereo,atrim=end={open_s + title_s - FADE:.4f}[a0]"]
    streams = "[v0][a0]"
    for i, p in enumerate(parts[1:], 2):
        c = av.open(p)
        seconds = length(p)
        filters.append(f"[{i}:v]{norm}[v{i}]")
        if c.streams.audio:
            filters.append(f"[{i}:a]apad,atrim=end={seconds:.4f},asetpts=N/SR/TB[a{i}]")
        else:
            filters.append(f"anullsrc=r=48000:cl=stereo,atrim=end={seconds:.4f}[a{i}]")
        streams += f"[v{i}][a{i}]"
    graph = ";".join(filters) + f";{streams}concat=n={len(parts)}:v=1:a=1[v][a]"
    subprocess.run([os.path.join(BIN, "ffmpeg"), "-y", "-loglevel", "error", *inputs, "-filter_complex", graph,
                    "-map", "[v]", "-map", "[a]", "-r", "60", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out], check=True)
    print("saved", out)


if __name__ == "__main__":
    main()
