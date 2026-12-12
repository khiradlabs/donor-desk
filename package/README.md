# package: the check matcher as one offline page

Status, 2026-12-12: built and verified on the invented sample data only.

- `check-matcher.html`: the whole tool in one file. Double-click to open. No install, no network.
- `guide.html`: one printable page for the Development Coordinator.
- `dist/check-matcher.zip`: the page, the guide and three sample files (checks, donors, appeal codes).

## What the page does

Drop a check scan export and a donor export (CSV), or press "Try with sample data". Check the column matches. Press Match checks. Review the "Needs a person" list. Download the results as CSV (donor IDs only).

The page carries a Content-Security-Policy that forbids every network connection. The browser enforces it.

## Same logic as the Python matcher

`src/matcher.js` is a port of `checks/match_checks.py`: same tiers, flags and thresholds. The confidence model is the same trained scikit-learn model, exported tree by tree by `checks/export_model.py` into `src/model.json`.

```bash
sh package/parity_test
```

That runs the JavaScript inside `check-matcher.html` on the two sample files with node and compares with `artifacts/check_matches.csv`. Result on 2026-12-12: 120 of 120 rows match on status, suggested ID and confidence, and on every other column including the reason text.

One honest difference from Python: `match_checks.py` retrains the model on whatever donor file it is given. The page cannot train. It always uses the model trained on the 906 invented sample donors. On the sample the results are identical. On a real donor file the two could differ, and neither has been tested there.

The page also accepts things the Python script does not: dates as M/D/YYYY, ZIP+4, a yes/y/true/1 slip mark, and files with some optional columns missing. None of that affects the sample.

## Rebuild

```bash
python3 package/build.py
```

Run `uv run export_model.py` in `checks/` first if the matcher or its model changed.

## Scope

The food bank confirmed on 2026-12-12 that there are two problems: reading the details off a check, and matching them to a donor record. This package solves the second only. Until scanning works, the check details are typed into the spreadsheet by hand. The guide says so in step 2.

## Not tested

- Real donor data or a real scanner export.
- Opening by double-click from Finder, and Windows browsers. The check was done in the Claude browser pane, which loads the file as a data page.
- The browser's own save step for the download. The test confirmed the file name and contents, with the save intercepted.
- A real drag and drop of a file. Files were loaded through the page's test hook and the sample button.
- Printing on paper.
