// Records the demo: real pages running, with a caption bar. Writes raw/*.webm and timeline.json.
import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..', '..');
const segs = JSON.parse(fs.readFileSync(path.join(here, 'segments.json')));
const seg = Object.fromEntries(segs.map(s => [s.id, s]));
const url = p => pathToFileURL(path.join(root, p)).href;
const W = 1280, H = 720, PAD = 0.05;
fs.rmSync(path.join(here, 'raw'), { recursive: true, force: true });

const browser = await chromium.launch({ channel: 'chrome', headless: true });
const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1.5 });
const page = await ctx.newPage();
fs.mkdirSync(path.join(here, 'raw'), { recursive: true });
const t0 = Date.now();
const timeline = [];
// Capture by screenshot. Chrome's built-in recorder left the bottom strip blank.
const shots = []; let capturing = true;
const loop = (async () => { let i = 0; while (capturing) { const at = (Date.now() - t0) / 1000; const f = `f${String(++i).padStart(5, '0')}.jpg`;
  try { await page.screenshot({ path: path.join(here, 'raw', f), type: 'jpeg', quality: 90 }); shots.push({ f, at }); } catch (e) { await new Promise(r => setTimeout(r, 50)); } } })();
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function caption(text) {
  await page.evaluate(t => {
    let c = document.getElementById('__cap');
    if (!c) { c = document.createElement('div'); c.id = '__cap'; document.documentElement.appendChild(c);
      c.setAttribute('style', 'position:fixed;left:0;right:0;bottom:0;z-index:2147483647;background:#16243a;color:#fff;font:600 24px/1.3 -apple-system,Helvetica,Arial,sans-serif;padding:14px 28px;text-align:center;border-top:3px solid #8ed81f'); }
    c.innerHTML = '';
    if (!location.pathname.endsWith('cards.html') && !location.pathname.endsWith('p2-how.html')) { const g = document.createElement('span'); g.textContent = 'SAMPLE DATA, ALL INVENTED';
      g.setAttribute('style', 'display:block;color:#8ed81f;font:700 12px/1 -apple-system,Helvetica,Arial,sans-serif;letter-spacing:1.5px;margin:-4px 0 6px'); c.appendChild(g); }
    c.appendChild(document.createTextNode(t));
    document.body.style.paddingBottom = '110px';
  }, text);
}
async function zoom(z) { await page.evaluate(z => { document.body.style.zoom = z; }, z); }
async function begin(id) { await caption(seg[id].caption); await sleep(250); timeline.push({ id, at: (Date.now() - t0) / 1000 }); return Date.now(); }
async function finish(id, started) { const left = (seg[id].dur + PAD) * 1000 - (Date.now() - started); if (left > 0) await sleep(left); }
async function smoothScroll(toY, ms) { await page.evaluate(([y, ms]) => new Promise(r => { const s = scrollY, t = performance.now(); (function f(n) { const k = Math.min(1, (n - t) / ms); scrollTo(0, s + (y - s) * (k < .5 ? 2 * k * k : 1 - 2 * (1 - k) * (1 - k))); k < 1 ? requestAnimationFrame(f) : r(); })(t); }), [toY, ms]); }
async function yOf(sel, offset = 90) { return page.evaluate(([s, o]) => { const e = [...document.querySelectorAll('h1,h2,h3,button,div,p,section,table')].find(e => e.matches(s)) || document.querySelector(s); return e ? Math.max(0, e.getBoundingClientRect().top + scrollY - o) : 0; }, [sel, offset]); }
async function yOfText(text, offset = 90) { return page.evaluate(([t, o]) => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n; while ((n = w.nextNode())) if (n.textContent.includes(t) && n.parentElement.offsetParent) return Math.max(0, n.parentElement.getBoundingClientRect().top + scrollY - o); return 0; }, [text, offset]); }
async function ring(locator) { await locator.evaluate(e => { e.style.outline = '5px solid #8ed81f'; e.style.outlineOffset = '4px'; }); }

let s;
const card = async id => { await page.evaluate(i => { location.hash = i; }, id); };
const hiwStep = async i => { await page.evaluate(i => document.getElementById('dots').children[i].click(), i); };
// s01 title, s02 problem
await page.goto(url('demo/video/cards.html') + '#s01'); s = await begin('s01'); await finish('s01', s);
await card('s02'); s = await begin('s02'); await finish('s02', s);

// s03 how-it-works page: mail, two files, the offline laptop
await page.goto(url('package/how-it-works.html'));
await page.evaluate(() => { document.getElementById('play').click(); document.body.style.zoom = Math.min(1.15, 640 / document.documentElement.scrollHeight); scrollTo(0, 0); });
await hiwStep(0);
s = await begin('s03');
await sleep(seg.s03.dur * 250); await hiwStep(1); await sleep(seg.s03.dur * 250); await hiwStep(2);
await finish('s03', s);

// s03b how a check is matched
await hiwStep(3); s = await begin('s03b'); await sleep(seg.s03b.dur * 220); await hiwStep(4); await sleep(seg.s03b.dur * 400); await hiwStep(5); await sleep(seg.s03b.dur * 180); await hiwStep(6); await finish('s03b', s);

// s04 chatbot vs our model
await page.goto(url('demo/video/cards.html') + '#s04'); s = await begin('s04'); await finish('s04', s);

// s05 how it learned
await card('s05'); s = await begin('s05'); await finish('s05', s);

// s07 the real page: load sample and match
await page.goto(url('package/check-matcher.html')); await zoom(1.2);
const sample = page.getByRole('button', { name: 'Try with sample data' });
await sample.evaluate(e => scrollTo(0, Math.max(0, e.getBoundingClientRect().top + scrollY - 300)));
s = await begin('s07');
await sample.evaluate(e => { e.style.outline = '4px solid #8ed81f'; e.style.outlineOffset = '1px'; }); await sleep(1200); await sample.click();
await sleep(1000);
const match = page.getByRole('button', { name: 'Match checks' });
await match.evaluate(e => scrollTo(0, Math.max(0, e.getBoundingClientRect().top + scrollY - 300)));
await ring(match); await sleep(1800); await match.click();
await sleep(400);
await finish('s07', s);

// s08 results
await page.evaluate(y => scrollTo(0, y), await yOfText('checks in this file', 170));
s = await begin('s08');
await sleep(seg.s08.dur * 620);
await smoothScroll(await yOfText('Needs a person: 48 checks', 60), 1000);
await finish('s08', s);

// p2a problem 2 section card
await page.goto(url('demo/video/cards.html') + '#p2a'); s = await begin('p2a'); await finish('p2a', s);

// p2b animated how-it-works for the call list
await page.goto(url('demo/video/p2-how.html'));
const p2 = async i => { await page.evaluate(i => step(i), i); };
s = await begin('p2b');
await sleep(seg.p2b.dur * 290); await p2(1); await sleep(seg.p2b.dur * 250); await p2(2); await sleep(seg.p2b.dur * 250); await p2(3);
await finish('p2b', s);

// p2c the real list
await p2(4); await sleep(500);
await page.goto(url('artifacts/weekly_call_list.html')); await zoom(1.25);
await page.evaluate(() => { for (const e of document.querySelectorAll('*')) { const p = getComputedStyle(e).position; if (p === 'sticky' || p === 'fixed') { if (e.id !== '__cap') e.style.position = 'static'; } } });
s = await begin('p2c');
await sleep(2200);
await smoothScroll(300, 3000);
await finish('p2c', s);

// p2d the test, as a simple chart
await page.goto(url('demo/video/cards.html') + '#p2d'); s = await begin('p2d'); await finish('p2d', s);

// s12 honest limits and next step
await page.goto(url('demo/video/cards.html') + '#s12'); s = await begin('s12'); await finish('s12', s);

// s13 close
await page.goto(url('demo/video/cards.html') + '#s13'); s = await begin('s13'); await finish('s13', s);
await sleep(500);

const total = (Date.now() - t0) / 1000;
capturing = false; await loop;
await ctx.close(); await browser.close();
let list = '';
shots.forEach((s, i) => { const d = (i + 1 < shots.length ? shots[i + 1].at : total) - s.at; list += `file 'raw/${s.f}'\nduration ${d.toFixed(4)}\n`; });
list += `file 'raw/${shots[shots.length - 1].f}'\n`;
fs.writeFileSync(path.join(here, 'frames.txt'), list);
fs.writeFileSync(path.join(here, 'timeline.json'), JSON.stringify({ total, first: shots[0].at, frames: shots.length, timeline }, null, 1));
console.log('captured', shots.length, 'frames in', total.toFixed(1) + 's', '=', (shots.length / total).toFixed(1), 'fps'); console.log(timeline.map(t => `${t.id}@${t.at.toFixed(1)}`).join(' '));
