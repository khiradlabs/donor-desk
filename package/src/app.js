/* Page logic for the offline check matcher. No network code anywhere in this file. */
(function () {
  "use strict";
  var M = CheckMatcher;
  var MODEL = JSON.parse(document.getElementById("model-data").textContent);
  var SAMPLE = JSON.parse(document.getElementById("sample-data").textContent);
  var $ = function (id) { return document.getElementById(id); };
  var el = function (tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };

  // What each file must hold. "names" are header spellings the page recognises by itself.
  var FIELDS = {
    scans: [
      { key: "payer_name_printed", label: "Name printed on the check", need: true, names: ["payer_name", "payer", "name_on_check", "maker", "maker_name", "account_holder", "name"] },
      { key: "amount_numeric", label: "Amount in numbers", need: true, names: ["amount", "amt", "amount_numbers", "courtesy_amount", "check_amount"] },
      { key: "amount_written", label: "Amount in words, as read", names: ["written_amount", "amount_words", "legal_amount", "amount_in_words"] },
      { key: "payer_zip", label: "ZIP code printed on the check", names: ["zip", "zipcode", "zip_code", "postal_code", "payer_zipcode"] },
      { key: "scan_id", label: "Scan or item number", names: ["scan", "scanid", "item", "item_id", "item_number", "sequence", "id"] },
      { key: "check_number", label: "Check number", names: ["check_no", "check_num", "checknumber", "serial"] },
      { key: "check_date", label: "Date on the check", names: ["date_on_check", "checkdate"] },
      { key: "deposit_date", label: "Deposit date", names: ["deposited", "depositdate", "batch_date"] },
      { key: "reply_slip_present", label: "Reply slip came back (yes or no)", names: ["slip_present", "reply_slip", "slip"] },
      { key: "reply_slip_appeal_code", label: "Appeal code on the slip", names: ["appeal_code", "appeal", "slip_appeal_code", "slip_appeal"] },
      { key: "reply_slip_id_printed", label: "Donor ID printed on the slip", names: ["slip_id", "slip_donor_id", "donor_id", "constituent_id", "reply_slip_id"] },
      { key: "reply_slip_barcode", label: "Barcode text on the slip", names: ["barcode", "slip_barcode"] },
      { key: "reply_slip_handwritten", label: "Handwritten note on the slip", names: ["handwritten", "slip_note", "slip_notes", "notes", "note", "comments"] }
    ],
    donors: [
      { key: "constituent_id", label: "Donor ID (constituent ID)", need: true, names: ["constituentid", "donor_id", "record_id", "system_record_id", "id"] },
      { key: "display_name", label: "Donor name", need: true, names: ["name", "full_name", "constituent_name", "addressee", "donor_name"] },
      { key: "zip", label: "ZIP code", names: ["zipcode", "zip_code", "postal_code", "preferred_zip"] },
      { key: "constituent_type", label: "Type (Individual, Household, Business ...)", names: ["type", "constituent_code", "record_type"] },
      { key: "do_not_solicit", label: "Do not solicit (yes or no)", names: ["dns", "no_solicit", "solicit_code"] }
    ],
    appeals: [
      { key: "appeal_code", label: "Appeal code", need: true, names: ["appeal", "appeal_id", "code"] }
    ]
  };
  var TITLES = { scans: "Check scan export", donors: "Donor export", appeals: "Appeal codes" };
  var files = { scans: null, donors: null, appeals: null };   // {name, header, rows, map}
  var results = null, usedSample = false;

  function norm(h) { return h.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, ""); }

  function autoMap(kind, header) {
    var map = {}, taken = {};
    var pick = function (test) {
      FIELDS[kind].forEach(function (f) {
        if (map[f.key]) return;
        var hit = header.filter(function (h) { return !taken[h] && test(f, norm(h)); })[0];
        if (hit) { map[f.key] = hit; taken[hit] = true; }
      });
    };
    pick(function (f, h) { return h === f.key; });
    pick(function (f, h) { return f.names.indexOf(h) >= 0; });
    return map;
  }

  function load(kind, name, text) {
    var parsed = M.parseCSV(text);
    if (!parsed.header.length || !parsed.rows.length) {
      say("err", name + " has no rows this page can read. Save it as CSV (comma separated) and try again.");
      return;
    }
    files[kind] = { name: name, header: parsed.header, rows: parsed.rows, map: autoMap(kind, parsed.header) };
    results = null;
    render();
  }

  function readFile(kind, file) {
    if (!file) return;
    if (/\.(xlsx?|numbers)$/i.test(file.name)) {
      say("err", file.name + " is a spreadsheet file. In Excel choose File, Save As, CSV (comma delimited), then use that file.");
      return;
    }
    var r = new FileReader();
    r.onload = function () { usedSample = false; load(kind, file.name, String(r.result)); };
    r.onerror = function () { say("err", "This computer could not read " + file.name + "."); };
    r.readAsText(file);
  }

  function say(cls, text) { var m = $("message"); m.className = "msg " + cls; m.textContent = text; }

  // ---- step 1: files ----
  function drawDrops() {
    ["scans", "donors", "appeals"].forEach(function (kind) {
      var box = $("drop-" + kind), f = files[kind];
      box.classList.toggle("done", !!f);
      $("got-" + kind).textContent = f ? f.name + ": " + f.rows.length + " rows" : "";
    });
  }

  // ---- step 2: columns ----
  function missing() {
    var out = [];
    ["scans", "donors", "appeals"].forEach(function (kind) {
      if (!files[kind]) { if (kind !== "appeals") out.push(TITLES[kind] + " (no file yet)"); return; }
      FIELDS[kind].forEach(function (f) { if (f.need && !files[kind].map[f.key]) out.push(f.label + " in the " + TITLES[kind].toLowerCase()); });
    });
    return out;
  }

  function drawMapping() {
    var host = $("mapping");
    host.textContent = "";
    ["scans", "donors", "appeals"].forEach(function (kind) {
      var f = files[kind];
      if (!f) return;
      host.appendChild(el("h3", TITLES[kind] + ": " + f.name));
      var wrap = el("div", null, "scroll"), table = el("table", null, "map"), head = el("tr");
      ["This page needs", "Column in your file", ""].forEach(function (h) { head.appendChild(el("th", h)); });
      var thead = el("thead"); thead.appendChild(head); table.appendChild(thead);
      var body = el("tbody");
      FIELDS[kind].forEach(function (field) {
        var tr = el("tr"), sel = el("select");
        sel.id = "map-" + kind + "-" + field.key;
        sel.setAttribute("aria-label", field.label);
        var none = el("option", field.need ? "Choose a column" : "Not in my file");
        none.value = ""; sel.appendChild(none);
        f.header.forEach(function (h) { var o = el("option", h); o.value = h; sel.appendChild(o); });
        sel.value = f.map[field.key] || "";
        sel.addEventListener("change", function () {
          if (sel.value) f.map[field.key] = sel.value; else delete f.map[field.key];
          results = null; render();
        });
        var td = el("td"); td.appendChild(sel);
        tr.appendChild(el("td", field.label + (field.need ? " (needed)" : "")));
        tr.appendChild(td);
        tr.appendChild(f.map[field.key] ? el("td", "Found", "ok")
          : field.need ? el("td", "Please choose", "need") : el("td", "Left out, that check is skipped", "skip"));
        body.appendChild(tr);
      });
      table.appendChild(body); wrap.appendChild(table); host.appendChild(wrap);
    });
    var miss = missing();
    $("run").disabled = miss.length > 0;
    $("run-note").textContent = miss.length ? "Still needed: " + miss.join("; ") + "." : "Columns are set. Press Match checks.";
    $("step-map").hidden = !(files.scans || files.donors);
  }

  // ---- step 3: run ----
  function isoDate(v) {
    var t = String(v === undefined ? "" : v).trim();
    var m = /^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4}|\d{2})$/.exec(t);
    if (!m) return t.slice(0, 10);
    var y = m[3].length === 2 ? "20" + m[3] : m[3];
    return y + "-" + ("0" + m[1]).slice(-2) + "-" + ("0" + m[2]).slice(-2);
  }
  function zip5(v) { var m = /\d{5}/.exec(String(v === undefined ? "" : v)); return m ? m[0] : String(v || "").trim(); }

  function canon(kind) {
    var f = files[kind];
    return f.rows.map(function (row, i) {
      var o = {};
      FIELDS[kind].forEach(function (field) { o[field.key] = f.map[field.key] ? row[f.map[field.key]] : undefined; });
      if (kind === "scans") {
        if (o.scan_id === undefined || String(o.scan_id).trim() === "") o.scan_id = "ROW-" + ("000" + (i + 1)).slice(-4);
        if (o.check_date !== undefined) o.check_date = isoDate(o.check_date);
        if (o.deposit_date !== undefined) o.deposit_date = isoDate(o.deposit_date);
        if (o.payer_zip !== undefined) o.payer_zip = zip5(o.payer_zip);
      }
      if (kind === "donors" && o.zip !== undefined) o.zip = zip5(o.zip);
      return o;
    });
  }

  function runMatch() {
    say("", "Matching on this computer ...");
    setTimeout(function () {
      try {
        var appeals = files.appeals ? new Set(canon("appeals").map(function (r) { return String(r.appeal_code).trim(); })) : null;
        var t0 = Date.now();
        results = M.run(canon("scans"), canon("donors"), appeals, MODEL);
        say("", "Done: " + results.length + " checks compared with " + files.donors.rows.length + " donor records in " +
          ((Date.now() - t0) / 1000).toFixed(1) + " seconds, on this computer.");
      } catch (e) {
        results = null;
        say("err", "The match stopped: " + e.message + ". Check the column choices above.");
      }
      render();
      if (results) $("results").scrollIntoView();
    }, 30);
  }

  // ---- results ----
  function pill(r) {
    var lvl = r.match_confidence_level, p = el("span", lvl + (r.confidence ? " (" + Math.round(parseFloat(r.confidence) * 100) + "%)" : ""),
      "pill " + (lvl === "No match found" ? "None" : lvl));
    return p;
  }

  function table(rows, names, why) {
    var wrap = el("div", null, "scroll"), t = el("table", null, "rows"), tr = el("tr");
    var heads = ["Scan", "Donor ID", "Status", "Match confidence", "Scanned fields"];
    if (names) heads = heads.concat(["Name printed on check", "Name on donor record"]);
    heads = heads.concat(["Record as", why]);
    heads.forEach(function (h) { tr.appendChild(el("th", h)); });
    var thead = el("thead"); thead.appendChild(tr); t.appendChild(thead);
    var body = el("tbody");
    rows.forEach(function (r) {
      var row = el("tr");
      row.appendChild(el("td", r.scan_id));
      row.appendChild(el("td", r.suggested_constituent_id));
      row.appendChild(el("td", r.status));
      var c = el("td"); c.appendChild(pill(r)); row.appendChild(c);
      row.appendChild(r.fields_agree === "yes" ? el("td", "Agree") : el("td", "Issue: " + r.fields_note, "bad"));
      if (names) {
        row.appendChild(el("td", r._payer + (r._payerZip ? " (" + r._payerZip + ")" : ""), "name"));
        row.appendChild(el("td", r._donorName || "none", "name"));
      }
      var rec = el("td", r.appeal_code);
      rec.appendChild(el("br")); rec.appendChild(el("b", r.amount_to_record));
      row.appendChild(rec);
      var why_ = el("td", r.reason, "why");
      if (r.slip_note) { why_.appendChild(el("br")); why_.appendChild(el("span", "Note on slip: " + r.slip_note, "slipnote")); }
      row.appendChild(why_);
      body.appendChild(row);
    });
    t.appendChild(body); wrap.appendChild(t);
    return wrap;
  }

  function share(pair) {
    if (!pair || !pair[1]) return "none";
    var p = 100 * pair[0] / pair[1];
    return pair[0] + " of " + pair[1] + " (" + (p === Math.round(p) ? p.toFixed(0) : p.toFixed(1)) + "%)";
  }

  function drawResults() {
    var host = $("results");
    host.hidden = !results;
    if (!results) return;
    var ready = results.filter(function (r) { return r.needs_review === "no"; });
    var review = results.filter(function (r) { return r.needs_review === "yes"; });
    var fresh = results.filter(function (r) { return r.suggested_constituent_id === "NEW"; });
    $("n-all").textContent = results.length;
    $("n-ready").textContent = ready.length;
    $("n-review").textContent = review.length;
    $("n-new").textContent = fresh.length;
    $("sample-label").hidden = !usedSample;
    $("no-appeals").hidden = !!files.appeals;

    var lv = $("levels"); lv.textContent = "";
    var meaning = { "High": "Match probability " + Math.round(MODEL.auto_at * 100) + "% or more",
      "Medium": Math.round(MODEL.medium_at * 100) + "% to under " + Math.round(MODEL.auto_at * 100) + "%",
      "Low": "Under " + Math.round(MODEL.medium_at * 100) + "%", "No match found": "No donor record is close. Suggested NEW" };
    ["High", "Medium", "Low", "No match found"].forEach(function (k) {
      var tr = el("tr");
      tr.appendChild(el("td", k));
      tr.appendChild(el("td", meaning[k]));
      tr.appendChild(el("td", String(results.filter(function (r) { return r.match_confidence_level === k; }).length)));
      tr.appendChild(el("td", String(ready.filter(function (r) { return r.match_confidence_level === k; }).length)));
      tr.appendChild(el("td", share(MODEL.held_out.levels[k])));
      lv.appendChild(tr);
    });

    var names = $("show-names").checked;
    $("names-note").hidden = !names;
    $("review-title").textContent = "Needs a person: " + review.length + " checks";
    $("ready-title").textContent = "Ready to enter: " + ready.length + " checks";
    var a = $("review-list"), b = $("ready-list");
    a.textContent = ""; b.textContent = "";
    a.appendChild(review.length ? table(review, names, "Why a person should look") : el("p", "No check needs a person."));
    b.appendChild(ready.length ? table(ready, names, "Basis") : el("p", "No check is ready without a person."));
  }

  function download() {
    if (!results) return;
    var blob = new Blob([M.toCSV(results)], { type: "text/csv;charset=utf-8" });
    var a = el("a"), url = URL.createObjectURL(blob), d = new Date();
    a.href = url;
    a.download = "check_matches_" + d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2) + ".csv";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
    $("download-note").textContent = "Saved " + a.download + " to this computer's Downloads folder. It holds donor IDs only, no names.";
  }

  function render() { drawDrops(); drawMapping(); drawResults(); }

  // ---- wiring ----
  ["scans", "donors", "appeals"].forEach(function (kind) {
    var box = $("drop-" + kind), input = $("file-" + kind);
    input.addEventListener("change", function () { readFile(kind, input.files[0]); input.value = ""; });
    ["dragenter", "dragover"].forEach(function (ev) {
      box.addEventListener(ev, function (e) { e.preventDefault(); box.classList.add("over"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      box.addEventListener(ev, function (e) { e.preventDefault(); box.classList.remove("over"); });
    });
    box.addEventListener("drop", function (e) { readFile(kind, e.dataTransfer.files[0]); });
  });
  window.addEventListener("dragover", function (e) { e.preventDefault(); });
  window.addEventListener("drop", function (e) { e.preventDefault(); });
  $("try-sample").addEventListener("click", function () {
    usedSample = true;
    load("scans", "sample check scans (invented)", SAMPLE.scans);
    load("donors", "sample donors (invented)", SAMPLE.donors);
    load("appeals", "sample appeal codes (invented)", SAMPLE.appeals);
    say("", "Sample data loaded: 120 invented checks and 906 invented donors. Press Match checks.");
  });
  $("run").addEventListener("click", runMatch);
  $("download").addEventListener("click", download);
  $("print").addEventListener("click", function () { window.print(); });
  $("show-names").addEventListener("change", drawResults);
  $("start-over").addEventListener("click", function () {
    files = { scans: null, donors: null, appeals: null }; results = null; usedSample = false;
    $("show-names").checked = false; say("", ""); render(); window.scrollTo(0, 0);
  });
  $("held-note").textContent = "The last column comes from a test on " + MODEL.held_out.checks.toLocaleString() +
    " made-up checks built from the invented sample donors. It is not a measure on real donors.";

  // For testing from the browser console or a test script. Loads CSV text as if a file was chosen.
  window.CheckMatcherApp = { load: function (kind, name, text) { usedSample = false; load(kind, name, text); },
    sample: SAMPLE, state: function () { return { files: files, results: results }; } };
  render();
})();
