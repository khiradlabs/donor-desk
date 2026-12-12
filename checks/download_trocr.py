"""One-time download of the optional TrOCR handwriting model. This is the ONLY
script in this folder that uses the network. It never sees a check image.

    uv run --group trocr python download_trocr.py
"""
import os
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(HERE / ".hf_cache"))

from huggingface_hub import snapshot_download  # noqa: E402

MODEL = "microsoft/trocr-base-handwritten"

if __name__ == "__main__":
    t = time.time()
    path = snapshot_download(
        MODEL,
        allow_patterns=["*.json", "*.txt", "*.model", "model.safetensors"],
    )
    print(f"downloaded {MODEL} to {path} in {time.time() - t:.0f}s")
