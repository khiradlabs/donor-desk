"""Wider test: 98 fake checks from 7 other seeds, Apple Vision reader only.
The reader was built while looking at the 14 checks in fake/, so this run is
the fairer number. Images go to a temp folder and are deleted afterwards.

    uv run evaluate_big.py
"""
import random
import tempfile
from pathlib import Path

import evaluate
import make_fake_checks as gen

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        labels = []
        for seed in range(7):
            gen.SEED = 5000 + seed * 17
            rng = random.Random(gen.SEED + 1)
            for spec in gen.build_specs():
                spec["file"] = f"s{seed}_{spec['file']}"
                gen.draw_check(spec, rng).save(Path(tmp) / spec["file"])
                labels.append(spec)
        evaluate.FAKE = Path(tmp)
        print(f"SYNTHETIC DATA: {len(labels)} fake checks from 7 other seeds.")
        evaluate.report("vision", evaluate.run("vision", labels))
