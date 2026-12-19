// stills.mjs: bundle once, render stills at the given times (seconds) to out/stills/.
// usage: node scripts/stills.mjs 0.5 1.2 2.3 ...   (or: node scripts/stills.mjs --sheet 0 14 0.25)
import {bundle} from '@remotion/bundler';
import {renderStill, selectComposition, openBrowser} from '@remotion/renderer';
import path from 'node:path';
import fs from 'node:fs';

const args = process.argv.slice(2);
let times = [];
let scale = 1;
const si = args.indexOf('--scale');
if (si >= 0) { scale = Number(args[si + 1]); args.splice(si, 2); }
if (args[0] === '--sheet') {
  const [a, b, step] = args.slice(1).map(Number);
  for (let t = a; t <= b + 1e-9; t += step) times.push(+t.toFixed(4));
} else times = args.map(Number);

const entry = path.resolve('src/index.ts');
const serveUrl = await bundle({entryPoint: entry, webpackOverride: (c) => c});
const browserExecutable = '/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell';
const browser = await openBrowser('chrome', {browserExecutable, chromiumOptions: {gl: 'swangle'}});
const inputProps = {format: process.env.TEASER_FORMAT || 'tall'};
const comp = await selectComposition({serveUrl, id: 'Teaser240', puppeteerInstance: browser, browserExecutable, inputProps});
fs.mkdirSync('out/stills', {recursive: true});
for (const t of times) {
  const frame = Math.min(comp.durationInFrames - 1, Math.round(t * comp.fps));
  const out = `out/stills/t${t.toFixed(3)}.png`;
  const t0 = Date.now();
  await renderStill({composition: comp, serveUrl, output: out, frame, puppeteerInstance: browser, scale, browserExecutable, chromiumOptions: {gl: 'swangle'}, inputProps});
  console.log(out, Date.now() - t0, 'ms');
}
await browser.close({silent: true});
