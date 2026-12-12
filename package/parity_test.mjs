// Parity test: the JavaScript matcher against the Python matcher's output.
//   node package/parity_test.mjs            (or: sh package/parity_test)
// Pass = same status and suggested ID on every row, confidence within 0.01.
import { readFileSync, existsSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const require = createRequire(import.meta.url);
const read = (p) => readFileSync(p, "utf8");

// Test the code that is actually inside the shipped page when it exists.
let M, model, source;
const page = join(here, "check-matcher.html");
if (existsSync(page) && !process.argv.includes("--src")) {
  const html = read(page);
  const grab = (id) => new RegExp(`<script id="${id}"[^>]*>([\\s\\S]*?)</script>`).exec(html)[1];
  M = new Function(grab("matcher-code") + "\nreturn CheckMatcher;")();
  model = JSON.parse(grab("model-data"));
  source = "check-matcher.html";
} else {
  M = require("./src/matcher.js");
  model = JSON.parse(read(join(here, "src/model.json")));
  source = "src/matcher.js";
}

const vectors = JSON.parse(read(join(here, "src/test_vectors.json")));
const simBad = vectors.sims.filter(([a, b, want]) => Math.abs(M.ratio(a, b) - want) > 1e-12 && !(a === b)).length;
const feat = (row) => Object.fromEntries(model.features.map((k, i) => [k, row[i]]));
const probGap = Math.max(...vectors.probes.map(([row, want]) => Math.abs(M.probability(model, feat(row)) - want)));
console.log(`code under test: ${source}`);
console.log(`similarity function: ${vectors.sims.length - simBad} of ${vectors.sims.length} test strings equal to Python`);
console.log(`model probability: largest gap from scikit-learn ${probGap.toExponential(1)} over ${vectors.probes.length} rows`);

const scans = M.parseCSV(read(join(root, "data/mcfb/p4b_check_scans.csv"))).rows;
const donors = M.parseCSV(read(join(root, "data/mcfb/p2_constituents.csv"))).rows;
const appeals = new Set(M.parseCSV(read(join(root, "data/mcfb/p2_appeals.csv"))).rows.map((r) => r.appeal_code.trim()));
const t0 = performance.now();
const ours = M.run(scans, donors, appeals, model);
const ms = performance.now() - t0;
const py = M.parseCSV(read(join(root, "artifacts/check_matches.csv"))).rows;

let gate = 0, every = 0;
const diffs = [];
py.forEach((want, i) => {
  const got = ours[i];
  const conf = (want.confidence === "" && got.confidence === "") ||
    Math.abs(parseFloat(want.confidence) - parseFloat(got.confidence)) <= 0.01;
  const ok = got.scan_id === want.scan_id && got.status === want.status &&
    got.suggested_constituent_id === want.suggested_constituent_id && conf;
  const all = M.COLUMNS.every((c) => got[c] === want[c]);
  gate += ok; every += all;
  if (!ok || !all) diffs.push(`${want.scan_id}: ` + M.COLUMNS.filter((c) => got[c] !== want[c])
    .map((c) => `${c}: python "${want[c]}" / javascript "${got[c]}"`).join(" | "));
});
const ready = ours.filter((r) => r.status === "Ready to enter").length;
console.log(`rows: python ${py.length}, javascript ${ours.length} (${ms.toFixed(0)} ms)`);
console.log(`PARITY GATE (status, suggested ID, confidence within 0.01): ${gate} of ${py.length} rows match`);
console.log(`every column identical, reason text included: ${every} of ${py.length} rows`);
console.log(`javascript counts: ${ready} ready to enter, ${ours.length - ready} need a person`);
diffs.forEach((d) => console.log("  differs " + d));
const pass = gate === py.length && ours.length === py.length && simBad === 0 && probGap < 1e-9;
console.log(pass ? "PASS" : "FAIL");
process.exit(pass ? 0 : 1);
