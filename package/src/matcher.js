/* Check matcher: a line-for-line port of checks/match_checks.py.
   Plain JavaScript, no libraries, no network code. Runs in a browser page or in node.
   The confidence model is the scikit-learn gradient boosting model trained by
   match_checks.py, exported as plain trees by checks/export_model.py. */
var CheckMatcher = (function () {
  "use strict";

  // ---- text similarity: port of Python difflib.SequenceMatcher(None, a, b).ratio() ----
  var simCache = new Map();
  function ratio(a, b) {
    var la = a.length, lb = b.length;
    if (la + lb === 0) return 1;
    var b2j = new Map();
    for (var j = 0; j < lb; j++) {
      var ch = b[j];
      if (!b2j.has(ch)) b2j.set(ch, []);
      b2j.get(ch).push(j);
    }
    var matched = 0, queue = [[0, la, 0, lb]];
    while (queue.length) {
      var q = queue.pop(), alo = q[0], ahi = q[1], blo = q[2], bhi = q[3];
      var besti = alo, bestj = blo, bestsize = 0, j2len = new Map();
      for (var i = alo; i < ahi; i++) {
        var newj2len = new Map(), js = b2j.get(a[i]) || [];
        for (var n = 0; n < js.length; n++) {
          var jj = js[n];
          if (jj < blo) continue;
          if (jj >= bhi) break;
          var k = (j2len.get(jj - 1) || 0) + 1;
          newj2len.set(jj, k);
          if (k > bestsize) { besti = i - k + 1; bestj = jj - k + 1; bestsize = k; }
        }
        j2len = newj2len;
      }
      while (besti > alo && bestj > blo && a[besti - 1] === b[bestj - 1]) { besti--; bestj--; bestsize++; }
      while (besti + bestsize < ahi && bestj + bestsize < bhi &&
             a[besti + bestsize] === b[bestj + bestsize]) bestsize++;
      if (bestsize) {
        matched += bestsize;
        if (alo < besti && blo < bestj) queue.push([alo, besti, blo, bestj]);
        if (besti + bestsize < ahi && bestj + bestsize < bhi) queue.push([besti + bestsize, ahi, bestj + bestsize, bhi]);
      }
    }
    return 2 * matched / (la + lb);
  }
  function sim(a, b) {
    if (!a || !b) return 0;
    if (a === b) return 1;
    var key = a + "\u0000" + b, v = simCache.get(key);
    if (v === undefined) { v = ratio(a, b); simCache.set(key, v); }
    return v;
  }

  function words(text) { return text.split(/\s+/).filter(Boolean); }

  // ---- names ----
  function makeName(text, surnames, suffixes) {
    var up = (text || "").toUpperCase().split(" AND ").join(" & ").replace(/[^A-Z0-9&,\s]/g, " ");
    var all = words(up.replace(/[&,]/g, " "));
    var name = { whole: all.filter(function (t) { return !suffixes.has(t); }).join(" "),
                 hadSuffix: all.some(function (t) { return suffixes.has(t); }), people: [] };
    up.split("&").forEach(function (part) {
      var comma = part.indexOf(",") >= 0;
      var toks = words(part.replace(/,/g, " ")).filter(function (t) { return !suffixes.has(t); });
      if (!toks.length) return;
      if (toks.length === 1) {
        name.people.push((name.hadSuffix || surnames.has(toks[0])) ? ["", toks[0]] : [toks[0], ""]);
        return;
      }
      if (comma || (surnames.has(toks[0]) && !surnames.has(toks[toks.length - 1]))) {
        toks = toks.slice(1).concat(toks.slice(0, 1));
      }
      name.people.push([toks[0], toks[toks.length - 1]]);
    });
    var last = "";
    for (var i = name.people.length - 1; i >= 0; i--) if (name.people[i][1]) { last = name.people[i][1]; break; }
    name.people = name.people.map(function (p) { return [p[0], p[1] || last]; });
    name.surnameOnly = name.people.length > 0 && name.people.every(function (p) { return !p[0]; });
    return name;
  }

  function personScore(cp, dp) {
    var cf = cp[0], cs = cp[1], df = dp[0], ds = dp[1], ss = sim(cs, ds);
    if (!cf) return [0.3 * ss, "surname"];
    if (cf.length === 1) return df.slice(0, 1) === cf ? [0.7 * ss, "initial"] : [0.0, "none"];
    var fs = sim(cf, df);
    if (fs === 1 && ss === 1) return [1.0, "exact"];
    return [fs * ss, (fs >= 0.8 && ss >= 0.8) ? "fuzzy" : "none"];
  }

  function tupleGreater(x, y) {          // Python tuple comparison: (score, kind, index)
    if (x[0] !== y[0]) return x[0] > y[0];
    if (x[1] !== y[1]) return x[1] > y[1];
    return x[2] > y[2];
  }

  function pairFeatures(c, czip, d) {
    var dn = d.name, best = [];
    c.people.forEach(function (cp) {
      var top = null;
      dn.people.forEach(function (dp, i) {
        var s = personScore(cp, dp), t = [s[0], s[1], i];
        if (top === null || tupleGreater(t, top)) top = t;
      });
      best.push(top || [0.0, "none", -1]);
    });
    var n = Math.max(best.length, 1), covered = new Set(), sum = 0, exact = 0, fuzzy = 0, initial = false;
    best.forEach(function (b) {
      sum += b[0];
      if (b[1] === "exact") exact++;
      if (b[1] === "fuzzy") fuzzy++;
      if (b[1] === "initial") initial = true;
      if (b[1] !== "none" && b[2] >= 0) covered.add(b[2]);
    });
    var surnameSim = 0, firstSim = 0;
    c.people.forEach(function (cp) {
      dn.people.forEach(function (dp) {
        surnameSim = Math.max(surnameSim, sim(cp[1], dp[1]));
        if (cp[0].length > 1) firstSim = Math.max(firstSim, sim(cp[0], dp[0]));
      });
    });
    return {
      name_score: sum / n, surname_sim: surnameSim, first_sim: firstSim,
      frac_exact: exact / n, frac_fuzzy: (exact + fuzzy) / n,
      initial_match: initial ? 1 : 0,
      has_initial_only: c.people.some(function (p) { return p[0].length === 1; }) ? 1 : 0,
      donor_covered: covered.size / Math.max(dn.people.length, 1),
      n_check: c.people.length, n_donor: dn.people.length,
      zip_equal: (czip && czip === d.zip) ? 1 : 0,
      zip3_equal: (czip && czip.slice(0, 3) === d.zip.slice(0, 3)) ? 1 : 0,
      surname_only: c.surnameOnly ? 1 : 0,
      whole_sim: sim(c.whole, dn.whole),
      donor_is_person: d.isPerson ? 1 : 0
    };
  }

  function candidates(c, czip, pool) {
    var out = [];
    pool.forEach(function (d) {
      if (d.isPerson) {
        var near = c.people.some(function (cp) {
          return d.name.people.some(function (dp) { return sim(cp[1], dp[1]) >= 0.75; });
        });
        if (!near) return;
      } else if (sim(c.whole, d.name.whole) < 0.6) return;
      out.push([d, pairFeatures(c, czip, d)]);
    });
    out.forEach(function (x) {
      var f = x[1], rivals = 0, sameZip = 0;
      out.forEach(function (y) {
        if (y[0] !== x[0] && y[1].name_score >= f.name_score - 0.02 && y[1].name_score > 0) {
          rivals++; sameZip += y[1].zip_equal;
        }
      });
      f.twins = Math.min(rivals, 10);
      f.twins_same_zip = Math.min(sameZip, 10);
    });
    return out;
  }

  // ---- confidence model: gradient boosting trees exported from scikit-learn ----
  function probability(model, f) {
    var x = model.features.map(function (k) { return Math.fround(f[k]); });  // sklearn uses float32
    var raw = model.init;
    for (var t = 0; t < model.trees.length; t++) {
      var tr = model.trees[t], n = 0;
      while (tr.l[n] !== -1) n = x[tr.f[n]] <= tr.t[n] ? tr.l[n] : tr.r[n];
      raw += model.learning_rate * tr.v[n];
    }
    return 1 / (1 + Math.exp(-raw));
  }

  function decide(scored, model) {
    if (!scored.length) return ["new", null, 0, 0];
    var d = scored[0][0], p = scored[0][1], p2 = scored.length > 1 ? scored[1][1] : 0;
    if (p < model.new_below) return ["new", d, p, p2];
    if (p >= model.auto_at && p - p2 >= model.margin) return ["auto", d, p, p2];
    return ["review", d, p, p2];
  }

  // ---- amounts and dates ----
  var ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(" ");
  var TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split(" ");
  var VALUES = {};
  ONES.forEach(function (w, i) { VALUES[w] = i; });
  TENS.forEach(function (w, i) { if (w !== "_") VALUES[w] = i * 10; });
  var VOCAB = Object.keys(VALUES).concat(["hundred", "thousand"]);

  function wordsToCents(text) {
    if (!text) return null;
    var t = text.toLowerCase(), cents = 0;
    var m = /(\d{1,2}|no|xx|oo)\s*[\/|l]\s*1?[0o]{2}\b/i.exec(t);
    if (m) { cents = /^\d+$/.test(m[1]) ? parseInt(m[1], 10) : 0; t = t.slice(0, m.index); }
    t = t.replace(/\bdollars?\b/g, " ");
    var total = 0, current = 0, seen = false;
    t.split(/[^a-z]+/).filter(function (x) { return x && x !== "and"; }).forEach(function (tok) {
      if (VOCAB.indexOf(tok) < 0) {
        var bestW = null, bestR = 0;
        VOCAB.forEach(function (w) { var r = ratio(w, tok); if (r >= 0.74 && r > bestR) { bestR = r; bestW = w; } });
        if (!bestW) return;
        tok = bestW;
      }
      seen = true;
      if (tok === "hundred") current = Math.max(current, 1) * 100;
      else if (tok === "thousand") { total += Math.max(current, 1) * 1000; current = 0; }
      else current += VALUES[tok];
    });
    return seen ? (total + current) * 100 + cents : null;
  }

  function moneyCents(text) {
    var clean = (text || "").replace(/[$,\s]/g, "");
    if (/^[+-]?(\d+\.?\d*|\.\d+)$/.test(clean)) return Math.round(parseFloat(clean) * 100);
    return wordsToCents(text || "");
  }
  function centsText(c) { return (c / 100).toFixed(2); }

  function isoDays(text) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec((text || "").trim());
    if (!m) return null;
    var y = +m[1], mo = +m[2], d = +m[3], ms = Date.UTC(y, mo - 1, d), dt = new Date(ms);
    if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return null;
    return Math.round(ms / 86400000);
  }

  function pct(p) { return (p * 100).toFixed(0) + "%"; }
  function round3(p) { return Math.round(p * 1000) / 1000; }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }
  function str(v) { return (v === undefined || v === null) ? "" : String(v); }

  function nameAgrees(c, d) {
    if (!d.isPerson) return sim(c.whole, d.name.whole) >= 0.8;
    for (var i = 0; i < c.people.length; i++) {
      var cp = c.people[i];
      var fits = d.name.people.map(function (dp) { return personScore(cp, dp)[1]; });
      if (fits.some(function (k) { return k === "exact" || k === "fuzzy" || k === "initial"; })) return true;
      if (!cp[0] && d.name.people.some(function (dp) { return sim(cp[1], dp[1]) >= 0.85; })) return true;
    }
    return false;
  }

  function levelOf(tier, conf, model) {
    if (tier === "new") return "No match found";
    return conf >= model.auto_at ? "High" : conf >= model.medium_at ? "Medium" : "Low";
  }

  var FIELD_ISSUES = [
    ["differs from written amount", "amount in numbers against amount in words"],
    ["different name", "slip ID against printed name"],
    ["printed slip ID", "barcode ID against printed slip ID"],
    ["no reply slip", "reply slip missing"],
    ["slip has no appeal", "appeal code missing on slip"],
    ["appeal", "appeal code"],
    ["stale check", "check date"], ["dated after", "check date"],
    ["date could not", "check date"], ["amount could not", "amount unreadable"],
    ["barcode could not", "barcode unreadable"], ["not in the donor file", "slip ID not in donor file"]];

  var COLUMNS = ["scan_id", "suggested_constituent_id", "confidence", "match_confidence_level", "tier",
    "appeal_code", "amount_to_record", "status", "needs_review", "fields_agree", "fields_note",
    "reason", "slip_note"];

  /* donorsIn: [{constituent_id, display_name, constituent_type, zip, do_not_solicit}]
     scans: rows keyed by the sample file's column names. A column that the file
     does not have is passed as undefined. appeals: Set of codes, or null to skip
     the appeal-list check. */
  function prepareDonors(donorsIn, model) {
    var suffixes = new Set(model.suffixes), personTypes = new Set(model.person_types);
    var isPerson = function (r) { return r.constituent_type === undefined || personTypes.has(str(r.constituent_type)); };
    var surnames = new Set();
    donorsIn.forEach(function (r) {
      if (!isPerson(r)) return;
      str(r.display_name).toUpperCase().split("&").forEach(function (part) {
        var t = words(part);
        if (t.length) surnames.add(t[t.length - 1]);
      });
    });
    var donors = donorsIn.map(function (r) {
      return { id: str(r.constituent_id), displayName: str(r.display_name), zip: str(r.zip).trim(),
               isPerson: isPerson(r), dns: str(r.do_not_solicit).trim().toLowerCase() === "yes",
               name: makeName(str(r.display_name), surnames, suffixes) };
    });
    return { donors: donors, surnames: surnames, suffixes: suffixes };
  }

  function run(scans, donorsIn, appeals, model) {
    var prep = prepareDonors(donorsIn, model), donors = prep.donors;
    var byId = new Map();
    donors.forEach(function (d) { byId.set(d.id, d); });
    var results = [];

    scans.forEach(function (s) {
      var flags = [], reason = "";
      var name = makeName(str(s.payer_name_printed), prep.surnames, prep.suffixes);
      var czip = str(s.payer_zip).trim();

      var barText = str(s.reply_slip_barcode).trim();
      var bar = /^\*?([A-Za-z]\d+)\|([^*|]*)\*?$/.exec(barText);
      var barId = bar ? bar[1].toUpperCase() : "", barAppeal = bar ? bar[2].trim() : "";
      if (barText && !bar) flags.push("barcode could not be read");
      var slipId = str(s.reply_slip_id_printed).trim().toUpperCase();
      if (barId && slipId && barId !== slipId) flags.push("barcode ID " + barId + " and printed slip ID " + slipId + " differ");

      var cands = candidates(name, czip, donors);
      var scored = cands.map(function (c) { return [c[0], probability(model, c[1])]; });
      scored.sort(function (x, y) { return y[1] - x[1]; });
      var dec = decide(scored, model), kind = dec[0], best = dec[1], p = dec[2], p2 = dec[3];

      var suggested = "NEW", tier = "new", conf = 0.0, auto = false;
      var idConflict = !!(barId && slipId && barId !== slipId);
      var usedId = "", conflict = null;
      var tries = [["barcode", barId], ["slip_id", slipId]];
      for (var t = 0; t < tries.length; t++) {
        var tname = tries[t][0], cid = tries[t][1];
        if (!cid) continue;
        var donor = byId.get(cid);
        if (!donor) { flags.push(tname.replace("_", " ") + " " + cid + " is not in the donor file"); continue; }
        if (nameAgrees(name, donor)) {
          suggested = cid; tier = tname; conf = model.id_confidence[tname]; usedId = cid;
          auto = !idConflict;
          reason = (tname === "barcode" ? "Barcode" : "Printed slip ID") + " gives " + cid +
                   " and the printed name fits that record";
          break;
        }
        flags.push((tname === "barcode" ? "barcode" : "slip") + " ID " + cid +
                   " belongs to a record with a different name");
        conflict = conflict || [tname, donor];
      }
      if (!usedId && conflict) {
        var cd = conflict[1];
        suggested = cd.id; tier = conflict[0]; conf = model.id_conflict_confidence;
        var sameFirst = name.people.some(function (cp) {
          return cd.name.people.some(function (dp) { return cp[0] && cp[0] === dp[0]; });
        });
        var sameZip = !!czip && czip === cd.zip;
        var shared = [["first name", sameFirst], ["ZIP", sameZip]]
          .filter(function (x) { return x[1]; }).map(function (x) { return x[0]; }).join(" and ");
        reason = "Slip points to " + cd.id + " but the printed name differs" +
          (shared ? "; " + shared + " match, so this may be a name change" : "") +
          ((best && p >= model.new_below && best !== cd)
            ? "; by name alone the nearest record is " + best.id + " (" + pct(p) + ")"
            : "; by name alone no record is close, so this may be a new donor");
      } else if (!usedId) {
        if (kind === "new") {
          suggested = "NEW"; tier = "new"; conf = round3(1 - p);
          reason = "No donor record is close to the printed name and ZIP" +
                   (best ? " (nearest " + best.id + " at " + pct(p) + ")" : "");
          flags.push("possible new donor");
        } else {
          suggested = best.id; tier = "name_zip"; conf = round3(p);
          var zipNote = best.zip === czip ? "same ZIP" : "different ZIP";
          auto = kind === "auto" && !flags.some(function (f) { return f.indexOf("ID") >= 0; });
          if (auto) {
            reason = "Printed name fits " + best.id + ", " + zipNote + ", no close second record";
          } else {
            var rival = (scored.length > 1 && p2 >= 0.05)
              ? "; " + scored[1][0].id + " is also possible (" + pct(p2) + ")" : "";
            reason = "Printed name is closest to " + best.id + " (" + pct(p) + ", " + zipNote + ")" + rival;
            flags.push("name match is not certain");
          }
        }
      }

      // Appeal
      var slipAppeal = str(s.reply_slip_appeal_code).trim();
      var slip = s.reply_slip_present === undefined
        ? !!(slipAppeal || slipId || barText || str(s.reply_slip_handwritten).trim())
        : ["yes", "y", "true", "1", "x"].indexOf(str(s.reply_slip_present).trim().toLowerCase()) >= 0;
      var appeal = barAppeal || slipAppeal;
      if (barAppeal && slipAppeal && barAppeal !== slipAppeal) flags.push("barcode appeal " + barAppeal + " and slip appeal " + slipAppeal + " differ");
      if (!slip) { flags.push("no reply slip, appeal set to " + model.default_appeal); appeal = appeal || model.default_appeal; }
      else if (!appeal) { flags.push("slip has no appeal code, appeal set to " + model.default_appeal); appeal = model.default_appeal; }
      else if (appeals && !appeals.has(appeal)) flags.push("appeal code " + appeal + " is not in the appeals list");

      // Amount: record the written amount, flag a difference.
      var num = moneyCents(str(s.amount_numeric));
      var written = s.amount_written === undefined ? num : moneyCents(str(s.amount_written));
      var amount = written !== null ? written : num;
      if (written === null || num === null) flags.push("an amount could not be read");
      else if (num !== written) flags.push("amount in numbers " + centsText(num) + " differs from written amount " + centsText(written) + ", written amount recorded");

      // Check date
      var dep = isoDays(str(s.deposit_date)), chk = isoDays(str(s.check_date));
      if (s.deposit_date === undefined || s.check_date === undefined) { /* not in this file */ }
      else if (dep === null || chk === null) flags.push("check date could not be read");
      else if (dep - chk > model.stale_days) flags.push("stale check, dated " + (dep - chk) + " days before deposit");
      else if (dep - chk < 0) flags.push("check is dated after the deposit date");

      if (suggested !== "NEW" && byId.get(suggested).dns) flags.push(suggested + " is marked do not solicit");

      var note = str(s.reply_slip_handwritten).trim().toLowerCase();
      var slipNote = !note ? "" : note.indexOf("address") >= 0 ? "address change"
        : note.indexOf("monthly") >= 0 ? "asks about monthly giving"
        : note.indexOf("no more mail") >= 0 ? "asks for no more mail"
        : note.indexOf("use for") === 0 ? "gift designation written on slip"
        : "handwritten note on slip, read it";

      results.push({
        scan_id: str(s.scan_id), suggested_constituent_id: suggested,
        confidence: (Math.trunc(conf * 100 + 1e-9) / 100).toFixed(2), tier: tier, appeal_code: appeal,
        amount_to_record: amount === null ? "" : centsText(amount), slip_note: slipNote,
        _confRaw: conf, _auto: auto, _reason: reason, _flags: flags,
        _dup: [str(s.check_number).trim(), name.whole, String(num)],
        _payer: str(s.payer_name_printed), _payerZip: czip,
        _donorName: suggested !== "NEW" ? byId.get(suggested).displayName : ""
      });
    });

    // Possible duplicates: same check number with the same payer or amount.
    var seen = new Map();
    results.forEach(function (r) {
      if (!seen.has(r._dup[0])) seen.set(r._dup[0], []);
      seen.get(r._dup[0]).push(r);
    });
    seen.forEach(function (group, number) {
      if (!number) return;
      group.forEach(function (r) {
        var twins = group.filter(function (o) { return o !== r && (o._dup[1] === r._dup[1] || o._dup[2] === r._dup[2]); })
          .map(function (o) { return o.scan_id; });
        if (twins.length) r._flags.push("possible duplicate of " + twins.join(", "));
      });
    });

    results.forEach(function (r) {
      var review = r._flags.length > 0 || !r._auto;
      r.needs_review = review ? "yes" : "no";
      r.status = review ? "Needs a person" : "Ready to enter";
      var shown = r._flags.filter(function (f) {
        return !(r._reason.indexOf("Slip points") === 0 && f.indexOf("different name") >= 0);
      });
      r.reason = (r._reason ? [r._reason] : []).concat(shown.map(cap)).join("; ");
      r.match_confidence_level = levelOf(r.tier, r._confRaw, model);
      if (r.tier === "new") r.confidence = "";
      var issues = [];
      r._flags.forEach(function (f) {
        for (var i = 0; i < FIELD_ISSUES.length; i++) {
          if (f.indexOf(FIELD_ISSUES[i][0]) >= 0) {
            if (issues.indexOf(FIELD_ISSUES[i][1]) < 0) issues.push(FIELD_ISSUES[i][1]);
            break;
          }
        }
      });
      r.fields_agree = issues.length ? "no" : "yes";
      r.fields_note = issues.join("; ");
    });
    return results;
  }

  // ---- CSV in and out ----
  function parseCSV(text) {
    text = text.replace(/^﻿/, "");
    var rows = [], row = [], cell = "", inQ = false;
    for (var i = 0; i < text.length; i++) {
      var ch = text[i];
      if (inQ) {
        if (ch === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else inQ = false; }
        else cell += ch;
      } else if (ch === '"') inQ = true;
      else if (ch === ",") { row.push(cell); cell = ""; }
      else if (ch === "\n" || ch === "\r") {
        if (ch === "\r" && text[i + 1] === "\n") i++;
        row.push(cell); cell = "";
        if (row.length > 1 || row[0] !== "") rows.push(row);
        row = [];
      } else cell += ch;
    }
    if (cell !== "" || row.length) { row.push(cell); if (row.length > 1 || row[0] !== "") rows.push(row); }
    var header = (rows.shift() || []).map(function (h) { return h.trim(); });
    return { header: header, rows: rows.map(function (r) {
      var o = {};
      header.forEach(function (h, i) { o[h] = r[i] === undefined ? "" : r[i]; });
      return o;
    }) };
  }

  function toCSV(results) {
    var esc = function (v) {
      v = str(v);
      if (/^[=+\-@\t\r]/.test(v)) v = "'" + v;        // stop a spreadsheet treating text as a formula
      return /[",\n\r]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
    };
    return [COLUMNS.join(",")].concat(results.map(function (r) {
      return COLUMNS.map(function (c) { return esc(r[c]); }).join(",");
    })).join("\r\n") + "\r\n";
  }

  return { run: run, parseCSV: parseCSV, toCSV: toCSV, sim: sim, ratio: ratio, probability: probability,
           COLUMNS: COLUMNS, moneyCents: moneyCents };
})();
if (typeof module !== "undefined" && module.exports) module.exports = CheckMatcher;
