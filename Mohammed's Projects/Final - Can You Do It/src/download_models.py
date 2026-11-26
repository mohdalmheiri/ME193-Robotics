"""Download the GGUF model files into models/ (about 0.5 GB for Qwen, 0.8 GB for Gemma).

Run from the project folder:
    python src/download_models.py                    # both models, default format (Q4_K_M)
    python src/download_models.py qwen               # just one model
    python src/download_models.py --quant Q4_0       # the other 4-bit format
    python src/download_models.py --quant all        # every format of every model

Uses only Python's built-in urllib, so it also works on the board without
installing anything. Files that are already there are skipped.
"""

import argparse
import os
import ssl
import sys
import urllib.request

import settings

# Python from python.org on macOS can't find the system's HTTPS certificates
# ("CERTIFICATE_VERIFY_FAILED"). certifi ships its own copy, so use it when it's
# installed (it is in the repo's main requirements); otherwise (e.g. on the
# board's Linux) the system certificates work as normal.
try:
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()


def download(url, path):
    """Stream `url` into `path`, printing progress. Writes to a .part file first,
    so a cut-off download never looks like a finished model file."""
    tmp = path + ".part"
    # urlopen follows Hugging Face's redirect to its file storage by itself
    with urllib.request.urlopen(url, context=SSL_CONTEXT) as response:
        total = int(response.headers.get("Content-Length", 0))
        done = 0
        with open(tmp, "wb") as f:
            while True:
                chunk = response.read(1 << 20)               # 1 MB at a time
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r  {done / 1e6:7.0f} / {total / 1e6:.0f} MB", end="", flush=True)
    print()
    if total and done != total:                              # connection dropped part way
        sys.exit(f"Download incomplete ({done} of {total} bytes); run again.")
    os.replace(tmp, path)                                    # rename only when complete


def main():
    parser = argparse.ArgumentParser(description="Download the pet's language models.")
    parser.add_argument("models", nargs="*", default=list(settings.MODELS),
                        choices=list(settings.MODELS), help="which models (default: all)")
    parser.add_argument("--quant", default=settings.QUANT,
                        choices=["Q4_K_M", "Q4_0", "all"], help="4-bit format (default: %(default)s)")
    args = parser.parse_args()

    os.makedirs(settings.MODELS_DIR, exist_ok=True)
    quants = ["Q4_K_M", "Q4_0"] if args.quant == "all" else [args.quant]
    for name in args.models:
        for quant in quants:
            path = settings.model_path(name, quant)
            if os.path.exists(path):
                print(f"{name} {quant}: already have {os.path.basename(path)}")
                continue
            print(f"{name} {quant}: downloading {os.path.basename(path)}")
            download(settings.model_url(name, quant), path)


if __name__ == "__main__":
    main()
