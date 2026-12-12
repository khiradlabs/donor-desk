"""Read one donation check image on this Mac. Nothing leaves the machine.

    from read_check import read_check
    result = read_check("fake/check_01.png")            # Apple on-device reader
    result = read_check("fake/check_02.png", reader="trocr")   # optional

    uv run read_check.py fake/check_01.png               # prints JSON

How it works:
1. The bottom strip with the bank routing and account numbers is cut off and
   thrown away before any text recognition runs. It is never read or stored.
2. The rest is cut into fields by position (see common.FIELD_BOXES).
3. Each field is read by Apple's on-device Vision text recognition (through
   the `ocrmac` package). With reader="trocr", the hand-filled lines are read
   by a local copy of microsoft/trocr-base-handwritten instead.

This file imports no network client. The TrOCR path loads its model from the
local folder .hf_cache with offline mode forced on.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

from common import (FIELD_BOXES, H, STRIP_CUT, W, parse_amount_digits,
                    parse_date, words_to_amount)

HERE = Path(__file__).resolve().parent
READERS = ("vision", "vision-crops", "trocr")
# Lines a person fills in. Only these go to TrOCR when reader="trocr".
HAND_FIELDS = ("date", "payee", "amount", "words", "memo")
LOW_CONFIDENCE = 0.5

_trocr = None  # (processor, model, torch), loaded once


def _load(image) -> Image.Image:
    img = image if isinstance(image, Image.Image) else Image.open(image)
    return ImageOps.exif_transpose(img).convert("RGB")


def remove_bank_strip(img: Image.Image) -> Image.Image:
    """Cut off the bottom strip that holds routing and account numbers."""
    return img.crop((0, 0, img.width, int(img.height * STRIP_CUT)))


def _field_crop(img: Image.Image, full_height: int, field: str) -> Image.Image:
    sx, sy = img.width / W, full_height / H
    l, t, r, b = FIELD_BOXES[field]
    crop = img.crop((int(l * sx), int(t * sy), int(r * sx), min(int(b * sy), img.height)))
    return ImageOps.expand(crop, border=24, fill="white")


def _vision_lines(crop: Image.Image) -> list[tuple[str, float]]:
    """Apple Vision on one field crop. Returns (text, confidence) top to bottom."""
    from ocrmac import ocrmac

    big = crop.resize((crop.width * 2, crop.height * 2), Image.LANCZOS)
    found = ocrmac.OCR(big, framework="vision", recognition_level="accurate",
                       language_preference=["en-US"]).recognize()
    # Vision boxes are (x, y, w, h) with y measured from the bottom.
    found.sort(key=lambda r: (-round(r[2][1] + r[2][3] / 2, 1), r[2][0]))
    return [(text.strip(), float(conf)) for text, conf, _ in found if text.strip()]


def _vision_page(img: Image.Image, full_height: int) -> dict[str, list[tuple[str, float]]]:
    """Read the whole strip-free check once, then sort each text line into
    the field box that holds its centre. Lines outside every box are dropped."""
    from ocrmac import ocrmac

    found = ocrmac.OCR(img, framework="vision", recognition_level="accurate",
                       language_preference=["en-US"]).recognize()
    sx, sy = img.width / W, full_height / H
    out: dict[str, list] = {f: [] for f in FIELD_BOXES}
    for text, conf, (x, y, w, h) in found:
        cx = (x + w / 2) * img.width / sx
        cy = (1 - (y + h / 2)) * img.height / sy
        for field, (l, t, r, b) in FIELD_BOXES.items():
            if l <= cx <= r and t <= cy <= b and text.strip():
                out[field].append((cy, x, text.strip(), float(conf)))
                break
    return {f: [(t, c) for _, _, t, c in sorted(v, key=lambda r: (round(r[0] / 12), r[1]))]
            for f, v in out.items()}


def _tight(crop: Image.Image) -> Image.Image:
    """Trim a field crop to its ink, ignoring long ruled lines. TrOCR was
    trained on tight single-line crops."""
    import numpy as np

    dark = np.asarray(crop.convert("L")) < 140
    dark[dark.mean(axis=1) > 0.5, :] = False   # ruled lines
    dark[:, dark.mean(axis=0) > 0.5] = False   # box sides
    ys, xs = np.where(dark)
    if len(xs) < 20:
        return crop
    box = (max(xs.min() - 12, 0), max(ys.min() - 10, 0),
           min(xs.max() + 12, crop.width), min(ys.max() + 10, crop.height))
    return crop.crop(box)


def _trocr_lines(crop: Image.Image) -> list[tuple[str, float]]:
    """Local TrOCR handwriting model. Reads the crop as one text line."""
    global _trocr
    if _trocr is None:
        os.environ["HF_HOME"] = str(HERE / ".hf_cache")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        from transformers.utils import logging as hf_logging

        hf_logging.set_verbosity_error()
        name = "microsoft/trocr-base-handwritten"
        processor = TrOCRProcessor.from_pretrained(name, local_files_only=True)
        model = VisionEncoderDecoderModel.from_pretrained(name, local_files_only=True)
        model.eval()
        _trocr = (processor, model, torch)
    processor, model, torch = _trocr
    with torch.no_grad():
        pixels = processor(images=_tight(crop), return_tensors="pt").pixel_values
        out = model.generate(pixels, max_new_tokens=48, output_scores=True,
                             return_dict_in_generate=True)
    text = processor.batch_decode(out.sequences, skip_special_tokens=True)[0].strip()
    probs = [torch.softmax(s, dim=-1).max().item() for s in out.scores]
    conf = sum(probs) / len(probs) if probs else 0.0
    return [(text, conf)] if text else []


def _joined(lines) -> tuple[str, float]:
    if not lines:
        return "", 0.0
    return " ".join(t for t, _ in lines), sum(c for _, c in lines) / len(lines)


def _strip_label(text: str, pattern: str) -> str:
    return re.sub(pattern, " ", text, flags=re.I).strip(" .:_-|")


def read_check(image, reader: str = "vision") -> dict:
    """Read one check image (a path or a PIL image). Returns a dict that
    json.dumps can write. `reader` is "vision" (default, use this) or "trocr".
    """
    if reader not in READERS:
        raise ValueError(f"reader must be one of {READERS}")
    full = _load(image)
    img = remove_bank_strip(full)  # the bank numbers are gone from here on
    del full

    full_height = int(round(img.height / STRIP_CUT))
    raw = _vision_page(img, full_height) if reader != "vision-crops" else {}
    for field in FIELD_BOXES:
        if reader == "vision-crops":
            raw[field] = _vision_lines(_field_crop(img, full_height, field))
        elif reader == "trocr" and field in HAND_FIELDS:
            raw[field] = _trocr_lines(_field_crop(img, full_height, field))

    conf: dict[str, float] = {}

    payer = raw["payer"]
    payer_name = payer[0][0] if payer else ""
    payer_address = ", ".join(t for t, _ in payer[1:])
    conf["payer_name"] = payer[0][1] if payer else 0.0
    conf["payer_address"] = (sum(c for _, c in payer[1:]) / len(payer[1:])) if payer[1:] else 0.0

    text, c = _joined(raw["check_number"])
    runs = re.findall(r"\d{3,}", text)
    check_number = max(runs, key=len) if runs else ""
    conf["check_number"] = c if check_number else 0.0

    date_raw, c = _joined(raw["date"])
    date_raw = _strip_label(date_raw, r"\bdate\b")
    date = parse_date(date_raw)
    conf["date"] = c if date else 0.0

    payee, c = _joined(raw["payee"])
    payee = _strip_label(payee, r"\b(pay to the|order of)\b")
    conf["payee"] = c if payee else 0.0

    amount_raw, c = _joined(raw["amount"])
    amount = parse_amount_digits(amount_raw)
    conf["amount_digits"] = c if amount is not None else 0.0

    words, c = _joined(raw["words"])
    words = _strip_label(words, r"\bdollars\b")
    words_value = words_to_amount(words)
    conf["amount_words"] = c if words_value is not None else 0.0

    memo, c = _joined(raw["memo"])
    memo = _strip_label(memo, r"^\s*memo\b")
    conf["memo"] = c if memo else 0.0

    amounts_agree = (amount is not None and words_value is not None
                     and abs(amount - words_value) < 0.005)
    needs_review = sorted(f for f, v in conf.items() if v < LOW_CONFIDENCE)
    if not amounts_agree:
        needs_review.append("amounts_disagree")

    return {
        "payer_name": payer_name,
        "payer_address": payer_address,
        "payee": payee,
        "date": date,
        "date_as_written": date_raw,
        "amount_digits": None if amount is None else f"{amount:.2f}",
        "amount_digits_as_written": amount_raw,
        "amount_words": words,
        "amount_words_value": None if words_value is None else f"{words_value:.2f}",
        "amounts_agree": amounts_agree,
        "check_number": check_number,
        "memo": memo,
        "confidence": {k: round(v, 3) for k, v in conf.items()},
        "needs_review": needs_review,
        "reader": "trocr-base-handwritten-local + apple-vision-on-device"
                  if reader == "trocr" else "apple-vision-on-device",
        "bank_strip": "removed before reading, not stored",
    }


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    chosen = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--reader=")), "vision")
    if not args:
        sys.exit("usage: read_check.py IMAGE [--reader=trocr]")
    print(json.dumps(read_check(args[0], reader=chosen), indent=2))
