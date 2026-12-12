// Drops glitched frames (caption bar missing), then muxes frames and voice into ../donor-desk-demo.mp4
import fs from 'node:fs'; import cp from 'node:child_process';
const tl = JSON.parse(fs.readFileSync('timeline.json'));
const lines = fs.readFileSync('frames.txt', 'utf8').trim().split('\n');
const shots = []; for (let i = 0; i + 1 < lines.length; i += 2) shots.push({ f: lines[i].slice(6, -1), d: parseFloat(lines[i + 1].slice(9)) });
const probe = cp.execFileSync('ffmpeg', ['-v', 'error', '-start_number', '1', '-i', 'raw/f%05d.jpg', '-vf', 'crop=16:8:1890:1066,scale=1:1', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], { maxBuffer: 1 << 26 });
let out = '', dropped = 0, last = null, carry = 0;
shots.forEach((s, i) => { const ok = probe[i] < 45; if (!ok) { dropped++; if (last) last.d += s.d; else carry += s.d; return; } last = { f: s.f, d: s.d + carry }; carry = 0; s.keep = last; });
const kept = shots.filter(s => s.keep).map(s => s.keep);
kept.forEach(k => { out += `file '${k.f}'\nduration ${k.d.toFixed(4)}\n`; }); out += `file '${kept[kept.length - 1].f}'\n`;
fs.writeFileSync('frames.clean.txt', out);
console.log('frames', shots.length, 'dropped as glitched', dropped);
const args = ['-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', 'frames.clean.txt']; let f = '', mix = '';
tl.timeline.forEach((t, i) => { args.push('-i', `audio_fit/${t.id}.wav`); const ms = Math.round((t.at - tl.first + 0.15) * 1000); f += `[${i + 1}:a]aresample=48000,adelay=${ms}|${ms}[a${i}];`; mix += `[a${i}]`; });
f += `${mix}amix=inputs=${tl.timeline.length}:normalize=0,apad[aout];[0:v]fps=30,scale=1920:1080:flags=lanczos,format=yuv420p[v]`;
args.push('-filter_complex', f, '-map', '[v]', '-map', '[aout]', '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-c:a', 'aac', '-b:a', '160k', '-t', String(tl.total - tl.first), '-movflags', '+faststart', '../donor-desk-demo.mp4');
cp.execFileSync('ffmpeg', args, { stdio: 'inherit' });
