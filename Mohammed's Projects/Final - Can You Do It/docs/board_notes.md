# Moving the language model to the UNO Q (research, not built yet)

Notes from 2026-11-25, written before the board arrives.

## How Python packages get onto the board in the class workflow

From the professor's guide (`Public stuff/UNOQ code/DevelopingUNOQAppsInVSCode.md`)
and how my earlier apps were set up:

- An app is a folder with `app.yaml`, `python/main.py` and `sketch/`. It lives
  in `/home/arduino/ArduinoApps/<app>` on the board.
- `tools/deploy.py` copies only my source files, then runs
  `arduino-app-cli app start`. It never copies the hidden `.cache` folder.
- `python/main.py` runs **inside a Docker container**. Packages listed in
  `python/requirements.txt` are pip-installed by App Lab into the app's own
  virtual environment, `/app/.cache/.venv` (that's the path deploy.py's "Python in
  UNO Q container" option opens). The guide only says the `.cache` folders "hold the
  Python libraries App Lab installs on the board".
- My earlier apps used this for small or prebuilt packages: `paho-mqtt` (HW5, HW7),
  `numpy==2.5.1` (HW7, HW9).
- PyTorch was never installed on the board: MT2, HW7 and HW9 all ported their
  networks to plain numpy instead. So no earlier app installed a big compiled package.

## Will llama-cpp-python install there?

- **PyPI has no prebuilt file for it**, only the 79 MB source code. A plain
  `llama-cpp-python` line in `requirements.txt` would make pip **compile
  llama.cpp inside the app container**. That needs cmake (pip can fetch it) and a
  C/C++ compiler (probably not in App Lab's container image). Even with a compiler,
  building on four Cortex-A53 cores would take a long time and a lot of memory.
  **Likely to fail or time out.**
- **A prebuilt ARM Linux version exists** on the project's own package index:
  `llama_cpp_python-0.3.38-py3-none-manylinux2014_aarch64.whl` at
  `https://abetlen.github.io/llama-cpp-python/whl/cpu`. pip accepts this line at
  the top of `requirements.txt`:

      --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
      llama-cpp-python==0.3.38

  Unknowns: (1) whether App Lab's installer passes that option through to pip;
  (2) whether that build assumes newer ARM instructions than the Cortex-A53 has
  (it would then crash with "Illegal instruction"); (3) whether the container's
  Python and C library versions match the file.
- **Test this first**, before anything else:

      python3 tools/deploy.py --cmd "uname -m; nproc; free -m"
      # then in "Python in UNO Q container":
      from llama_cpp import Llama        # import works?
      Llama("models/qwen2.5-0.5b-instruct-q4_k_m.gguf", n_threads=2)   # loads without crashing?

## Fallback: call llama.cpp's own program instead

If the Python package won't install or crashes, build llama.cpp's command-line
programs (`llama-cli`, `llama-server`) for the board once, for example in an arm64
Docker container on the M1 laptop with `-DGGML_NATIVE=OFF -march=armv8-a` so it
runs on the A53. Then copy the binary into the app and call it from Python:

- `llama-server -m model.gguf --threads 2 --ctx-size 1024` runs a small local web
  server. Python sends each message to it, with the same GBNF grammar text and
  `"n_probs": 1` for the confidence.
- The same GGUF files, prompt, grammar and whitelist work unchanged. Only
  `Translator.translate()` in `src/llm.py` would change.

## Other board risks

- **Speed:** Cortex-A53 cores lack the fast int8 dot-product instructions llama.cpp
  uses on newer ARM chips. Expect several times slower than the laptop. Try Q4_0
  (often faster on ARM) against Q4_K_M, and 1, 2 and 4 threads (`--threads`, `--quant`).
- **CPU sharing:** MT2's first version used all 4 cores (389% CPU). The model at 4
  threads would compete with MQTT, the matrix and the IMU. 2 threads may be the
  better trade-off.
- **Memory:** the whole Python process peaked at 907 MB with Qwen and 1683 MB with
  Gemma on the laptop (more than the 0.6 / 1.1 GB estimated beforehand). Next to
  Linux, Docker and App Lab in 4 GB, Qwen should fit comfortably; Gemma is tighter.
  Not measured on the board yet.
- **Model files** (0.5-0.8 GB) are too big for git. Copy them to the board once
  (`scp`, or `download_models.py` on the board), outside the app folder that
  deploy.py copies.
