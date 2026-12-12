"""Draw fake US donation checks for testing the local reader.

Everything here is invented: names, addresses, bank, numbers. The bank-number
strip uses the invalid routing number 000000000. Fixed seed, so the same
images come out every run.

    uv run make_fake_checks.py        # writes fake/*.png and fake/labels.json

Half the checks are filled in a printed font (typed business checks). Half are
filled in a handwriting-style font (personal checks). On both kinds the payer
block and check number are printed, as on real checks. Two extra checks have
digits and words that disagree on purpose, to test the amounts_agree flag.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from common import DRAW_AT, FIELD_BOXES, H, W, amount_to_words

SEED = 20261212
OUT = Path(__file__).resolve().parent / "fake"
SUP = "/System/Library/Fonts/Supplemental/"
SYS = "/System/Library/Fonts/"

PRINTED_FONTS = [
    ("Courier New", SUP + "Courier New Bold.ttf", 0),
    ("Arial", SUP + "Arial.ttf", 0),
    ("Times New Roman", SUP + "Times New Roman.ttf", 0),
    ("Courier New", SUP + "Courier New.ttf", 0),
    ("Arial Narrow", SUP + "Arial Narrow.ttf", 0),
    ("Times New Roman", SUP + "Times New Roman Bold.ttf", 0),
]
HAND_FONTS = [
    ("Bradley Hand", SUP + "Bradley Hand Bold.ttf", 0),
    ("Noteworthy", SYS + "Noteworthy.ttc", 0),
    ("Marker Felt", SYS + "MarkerFelt.ttc", 0),
    ("Snell Roundhand", SUP + "SnellRoundhand.ttc", 0),
    ("Apple Chancery", SUP + "Apple Chancery.ttf", 0),
    ("Chalkboard SE", SUP + "ChalkboardSE.ttc", 0),
]
LABEL_FONT = SUP + "Arial.ttf"
LABEL_BOLD = SUP + "Arial Bold.ttf"
STRIP_FONT = SUP + "Courier New Bold.ttf"
SIGN_FONT = SUP + "SnellRoundhand.ttc"

PEOPLE = [
    ("Marisol T. Quintanar", "4418 Wrenfield Loop", "Conroe, TX 77301"),
    ("Desmond & Aila Varga", "92 Copper Kettle Ct", "The Woodlands, TX 77381"),
    ("Thaddeus Oyelaran", "1307 Pine Sorrel Dr", "Willis, TX 77378"),
    ("Priya N. Halvorsen", "650 Bluejack Bend Apt 12", "Magnolia, TX 77354"),
    ("Cornelius J. Abernathy", "2281 Sawmill Hollow Rd", "Montgomery, TX 77356"),
    ("Yolanda Fitzwilliam", "17 Heron Marsh Way", "Spring, TX 77386"),
    ("Bartholomew Nakashima", "8840 Longleaf Terrace", "New Caney, TX 77357"),
]
BUSINESSES = [
    ("Pinewood Tool & Die LLC", "3900 Foundry Spur Rd", "Conroe, TX 77303"),
    ("Lantern Creek Dental PLLC", "211 Stagecoach Plaza Ste 4", "Magnolia, TX 77355"),
    ("Three Mules Feed Supply", "15012 Old Tram Rd", "Splendora, TX 77372"),
    ("Okafor & Lindqvist CPAs", "700 Sycamore Exchange Ste 210", "The Woodlands, TX 77380"),
    ("Brazos Bend Roofing Inc", "5527 Quarry Gate Dr", "Willis, TX 77318"),
    ("Saltgrass Print Works", "48 Depot Alley", "Conroe, TX 77301"),
    ("Harrow & Finch Hardware", "1190 Mill Pond Pkwy", "Montgomery, TX 77316"),
]
BANKS = ["First Pinewood Bank", "Sam Houston Trail Credit Union", "Lone Cypress State Bank"]
MEMOS = ["Holiday food drive", "Donation", "Year-end gift", "In memory of Ruth",
         "Backpack program", "Monthly gift", "Mobile pantry", "Thanksgiving boxes",
         "Senior box program", "General fund", "Matching gift 2026", "Food drive",
         "December gift", "Annual pledge"]
AMOUNTS = [25.00, 50.00, 100.00, 250.00, 1000.00, 37.50, 2500.00, 125.75,
           75.00, 500.00, 1845.20, 15.00]
PAYEE = "Montgomery County Food Bank"


def font(path: str, size: int, index: int = 0) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size, index=index)


def fit(draw, text, path, size, max_width, index=0):
    """Shrink the font until the text fits the field width."""
    while size > 18:
        f = font(path, size, index)
        if draw.textlength(text, font=f) <= max_width:
            return f
        size -= 2
    return font(path, size, index)


def fmt_date(rng, month, day, year, handwritten):
    if not handwritten:
        return f"{month:02d}/{day:02d}/{year}"
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return rng.choice([
        f"{month}/{day}/{year % 100:02d}",
        f"{names[month - 1]} {day}, {year}",
        f"{month:02d}-{day:02d}-{year}",
        f"{month}/{day}/{year}",
    ])


def draw_check(spec: dict, rng: random.Random) -> Image.Image:
    img = Image.new("RGB", (W, H), spec["paper"])
    d = ImageDraw.Draw(img)
    ink = spec["ink"]
    d.rectangle((6, 6, W - 7, H - 7), outline=(90, 100, 110), width=3)

    # Printed parts, the same on every check.
    x, y = DRAW_AT["payer"]
    d.text((x, y), spec["payer_name"], font=font(LABEL_BOLD, 30), fill=(20, 20, 20))
    d.text((x, y + 40), spec["payer_address_lines"][0], font=font(LABEL_FONT, 26), fill=(20, 20, 20))
    d.text((x, y + 74), spec["payer_address_lines"][1], font=font(LABEL_FONT, 26), fill=(20, 20, 20))
    d.text((770, 34), "SPECIMEN - SYNTHETIC TEST IMAGE", font=font(LABEL_FONT, 20), fill=(150, 60, 60))
    d.text(DRAW_AT["check_number"], spec["check_number"], font=font(LABEL_BOLD, 38), fill=(20, 20, 20))
    d.text((975, 138), "DATE", font=font(LABEL_FONT, 22), fill=(60, 60, 60))
    d.line((1085, 170, 1450, 170), fill=(60, 60, 60), width=2)
    d.text((50, 222), "PAY TO THE", font=font(LABEL_FONT, 20), fill=(60, 60, 60))
    d.text((50, 246), "ORDER OF", font=font(LABEL_FONT, 20), fill=(60, 60, 60))
    d.line((265, 276, 1110, 276), fill=(60, 60, 60), width=2)
    d.text((1142, 224), "$", font=font(LABEL_BOLD, 40), fill=(20, 20, 20))
    d.rectangle((1185, 214, 1462, 282), outline=(60, 60, 60), width=2)
    d.line((45, 372, 1290, 372), fill=(60, 60, 60), width=2)
    d.text((1330, 340), "DOLLARS", font=font(LABEL_FONT, 24), fill=(60, 60, 60))
    d.text((50, 410), spec["bank"], font=font(LABEL_BOLD, 26), fill=(40, 60, 90))
    d.text((50, 505), "MEMO", font=font(LABEL_FONT, 20), fill=(60, 60, 60))
    d.line((135, 532, 700, 532), fill=(60, 60, 60), width=2)
    d.line((880, 532, 1450, 532), fill=(60, 60, 60), width=2)
    d.text((900, 470), spec["signature"], font=font(SIGN_FONT, 46), fill=ink)

    # Fake bank-number strip. 000000000 is not a valid routing number.
    d.text((120, 618), spec["strip_text_fake"], font=font(STRIP_FONT, 40), fill=(15, 15, 15))

    # Filled-in values, printed or handwriting-style.
    path, index = spec["_font_path"], spec["_font_index"]
    size = 40 if spec["style"] == "handwriting" else 34

    def put(field, text, y_jitter=True):
        bx = FIELD_BOXES[field]
        x0, y0 = DRAW_AT[field]
        f = fit(d, text, path, size, bx[2] - x0 - 25, index)
        dy = rng.randint(-3, 3) if (y_jitter and spec["style"] == "handwriting") else 0
        d.text((x0, y0 + dy), text, font=f, fill=ink)

    put("date", spec["date_text"])
    put("payee", spec["payee"])
    put("amount", spec["amount_text"])
    put("words", spec["amount_words_text"])
    put("memo", spec["memo"])

    # Scanner damage.
    if spec["rotation_deg"]:
        img = img.rotate(spec["rotation_deg"], resample=Image.BICUBIC, fillcolor=(255, 255, 255))
    if spec["blur_radius"]:
        img = img.filter(ImageFilter.GaussianBlur(spec["blur_radius"]))
    if spec["noise_sigma"]:
        arr = np.asarray(img).astype(np.float32)
        noise = np.random.default_rng(spec["_noise_seed"]).normal(0, spec["noise_sigma"], arr.shape)
        img = Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8))
    return img


def build_specs() -> list[dict]:
    rng = random.Random(SEED)
    amounts = AMOUNTS[:]
    rng.shuffle(amounts)
    memos = MEMOS[:]
    rng.shuffle(memos)
    people, businesses = PEOPLE[:], BUSINESSES[:]
    rng.shuffle(people)
    rng.shuffle(businesses)
    # (rotation, blur, noise) per check. Some clean, some damaged.
    damage = [(0, 0, 0), (1.2, 0, 0), (0, 0.8, 0), (-1.0, 0.6, 6), (0, 0, 9), (1.5, 0.9, 8)]
    specs = []
    for i in range(14):
        mismatch = i >= 12
        handwritten = i % 2 == 1
        k = i // 2
        fname, fpath, findex = (HAND_FONTS if handwritten else PRINTED_FONTS)[k % 6]
        name, street, city = (people if handwritten else businesses)[k]
        amount = amounts[i] if not mismatch else [340.00, 68.00][i - 12]
        # On the two mismatch checks the words say a different sum.
        words_amount = amount if not mismatch else [430.00, 86.00][i - 12]
        month, day = rng.choice([(11, rng.randint(1, 30)), (12, rng.randint(1, 11))])
        rot, blur, noise = damage[(k + (3 if handwritten else 0)) % 6]
        acct = "999" + "".join(str(rng.randint(0, 9)) for _ in range(7))
        check_no = str(rng.randint(1001, 9899))
        specs.append({
            "file": f"check_{i + 1:02d}.png",
            "style": "handwriting" if handwritten else "printed",
            "kind": "personal" if handwritten else "business",
            "font": fname,
            "payer_name": name,
            "payer_address_lines": [street, city],
            "payer_address": f"{street}, {city}",
            "payee": PAYEE,
            "date": f"2026-{month:02d}-{day:02d}",
            "date_text": fmt_date(rng, month, day, 2026, handwritten),
            "amount": amount,
            "amount_text": f"{amount:,.2f}",
            "amount_words_text": amount_to_words(
                words_amount, "no" if (handwritten and k % 3 == 2) else "digits"),
            "amount_words_value": words_amount,
            "amount_mismatch": mismatch,
            "memo": memos[i],
            "check_number": check_no,
            "bank": BANKS[i % 3],
            "signature": name.split("&")[0].split(" LLC")[0][:22] if handwritten else "A. Signer",
            "strip_text_fake": f"|:000000000|: {acct}||' {check_no}",
            "strip_account_fake": acct,
            "rotation_deg": rot,
            "blur_radius": blur,
            "noise_sigma": noise,
            "paper": rng.choice([(250, 250, 244), (240, 246, 250), (246, 250, 242)]),
            "ink": (15, 25, 90) if handwritten else (20, 20, 20),
            "_font_path": fpath,
            "_font_index": findex,
            "_noise_seed": SEED + i,
        })
    return specs


def main() -> None:
    OUT.mkdir(exist_ok=True)
    rng = random.Random(SEED + 1)
    specs = build_specs()
    for spec in specs:
        draw_check(spec, rng).save(OUT / spec["file"])
    labels = [{k: v for k, v in s.items() if not k.startswith("_")} for s in specs]
    (OUT / "labels.json").write_text(json.dumps(
        {"note": "SYNTHETIC. Every name, address and number is invented.",
         "seed": SEED, "checks": labels}, indent=2))
    n_hand = sum(s["style"] == "handwriting" for s in specs)
    print(f"wrote {len(specs)} fake checks to {OUT} "
          f"({len(specs) - n_hand} printed, {n_hand} handwriting-style, 2 with amounts that disagree on purpose)")


if __name__ == "__main__":
    main()
