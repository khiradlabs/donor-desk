"""Build package/check-matcher.html (one self-contained file) and the zip.

    python3 package/build.py

Standard library only. Reads package/src/*, the sample files in data/mcfb/, and
writes check-matcher.html and dist/check-matcher.zip. Run checks/export_model.py
first if the matcher model changed.
"""
import csv
import io
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
DATA = HERE.parent / "data" / "mcfb"
DONOR_COLUMNS = ["constituent_id", "display_name", "constituent_type", "zip", "do_not_solicit"]


def slim_csv(path: Path, columns: list[str]) -> str:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    w.writerows(csv.DictReader(open(path, newline="", encoding="utf-8")))
    return out.getvalue()


def safe_json(obj) -> str:
    return json.dumps(obj, separators=(",", ":")).replace("</", "<\\/")


def main() -> None:
    sample = {
        "scans": (DATA / "p4b_check_scans.csv").read_text(encoding="utf-8"),
        "donors": slim_csv(DATA / "p2_constituents.csv", DONOR_COLUMNS),
        "appeals": slim_csv(DATA / "p2_appeals.csv", ["appeal_code"]),
    }
    model = json.loads((SRC / "model.json").read_text())
    page = (SRC / "page.html").read_text(encoding="utf-8")
    for mark, text in (("/*STYLE*/", (SRC / "style.css").read_text()),
                       ("/*MODEL*/", safe_json(model)),
                       ("/*SAMPLE*/", safe_json(sample)),
                       ("/*MATCHER*/", (SRC / "matcher.js").read_text(encoding="utf-8")),
                       ("/*APP*/", (SRC / "app.js").read_text(encoding="utf-8"))):
        assert page.count(mark) == 1, mark
        page = page.replace(mark, text)
    low = page.lower()
    for banned in ("http://", "https://", "src=", "<link", "<img", "<iframe", "fetch(", "xmlhttprequest",
                   "websocket", "sendbeacon", "eventsource", "import(", "@import"):
        assert banned not in low, f"page must not contain {banned}"
    assert "url(" not in (SRC / "style.css").read_text().lower(), "styles must not load anything"
    out = HERE / "check-matcher.html"
    out.write_text(page, encoding="utf-8")

    dist = HERE / "dist"
    dist.mkdir(exist_ok=True)
    with zipfile.ZipFile(dist / "check-matcher.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.write(out, "check-matcher/check-matcher.html")
        if (HERE / "guide.html").exists():
            z.write(HERE / "guide.html", "check-matcher/guide.html")
        if (HERE / "trial-plan.html").exists():
            z.write(HERE / "trial-plan.html", "check-matcher/trial-plan.html")
        z.write(DATA / "p4b_check_scans.csv", "check-matcher/sample-data/sample_check_scans.csv")
        z.write(DATA / "p2_constituents.csv", "check-matcher/sample-data/sample_donors.csv")
        z.write(DATA / "p2_appeals.csv", "check-matcher/sample-data/sample_appeal_codes.csv")
    print(f"wrote {out} ({out.stat().st_size // 1024} KB) and {dist / 'check-matcher.zip'} "
          f"({(dist / 'check-matcher.zip').stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
