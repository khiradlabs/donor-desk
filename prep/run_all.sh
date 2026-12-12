#!/bin/sh
# Regenerate the synthetic data from a fixed seed and print every baseline number.
set -e
cd "$(dirname "$0")"
uv run generate.py --seed 42
echo
uv run check_synthetic.py
echo
if [ -f ../data/real-kdd98/cup98LRN.txt ]; then uv run python -I check_kdd.py; else echo "KDD file not present, skipped"; fi
