// cues.ts: the sound's cue sheet, written from the same numbers the picture uses.
// npx tsx scripts/cues.ts > audio/cues.json
// Events: what happens and when (seconds); curves: the buddy's and the camera's motion sampled at
// 240 Hz, so whooshes can follow the real on-screen speed and position (pan) of what moves.
import {poseAt} from '../src/choreo';
import {ACT, camAt, END, FILM, FREE, H, HOOK, IMPACTS, LOCAL, LOOP, OFF, PRIV, W} from '../src/timeline';
import {TILES} from '../src/scenes/Hook';
import {focusAt} from '../src/scenes/Free';
import {CHIP_HIT} from '../src/scenes/Private';
import {zoomAt} from '../src/scenes/Free';
import {stage} from '../src/scenes/Local';

type Ev = {t: number; type: string; [k: string]: unknown};
const ev: Ev[] = [];
const add = (t: number, type: string, extra: Record<string, unknown> = {}) => ev.push({t: +t.toFixed(4), type, ...extra});

// 1. Hook
add(0, 'open');
[0.0, 0.05, 0.1, 0.03, 0.08, 0.12, 0.14, 0.17].forEach((d, i) => add(Math.max(0, d + 0.02), 'tile', {i, x: TILES[i % TILES.length].x}));
'Stuck?'.split('').forEach((_, i) => add(HOOK.textIn + 0.06 + i * 0.045, 'letter', {i, n: 6}));
add(HOOK.shake, 'denied');
add(HOOK.rise, 'rise');
add(HOOK.halo, 'halo');
add(HOOK.lookL, 'look', {dir: -1});
add(HOOK.lookR, 'look', {dir: 1});
add(HOOK.lookBack, 'look', {dir: 0});
[0, 1, 2].forEach((i) => add(HOOK.busy + 0.03 + i * 0.085, 'dot', {i}));
add(HOOK.busy, 'busy', {until: HOOK.out});
// 2. Act
add(ACT.caption + 0.02, 'word', {i: 0});
add(ACT.caption + 0.12, 'word', {i: 1});
add(ACT.aClick, 'click');
add(ACT.aClick + 0.05, 'toggle');
add(ACT.bClick, 'click');
for (let i = 0; i < ACT.bText.length; i++) add(ACT.bType + i * ACT.bRate, 'type', {i, ch: ACT.bText[i]});
add(ACT.cGrab, 'grab');
add(ACT.cDrop, 'drop');
[0, 1, 2, 3, 4].forEach((i) => add(ACT.pan[3] + 0.12 + i * 0.03, 'bar', {i}));
add(ACT.dCircle, 'scribble', {dur: ACT.dCircleDur});
add(ACT.dDone, 'celebrate', {big: 0});
add(ACT.captionOut, 'captionOut');
// 3. Free: two slow steps, then a tick each time a row crosses the centre as it spins up and lands
add(FREE.step1 + 0.1, 'detent', {i: 0});
add(FREE.step2 + 0.09, 'detent', {i: 1});
{
  let last = Math.floor(focusAt(FREE.spin) + 0.5);
  for (let t = FREE.spin; t < FREE.land + 0.15; t += 1 / 2000) {
    const f = focusAt(t);
    const row = Math.floor(f + 0.5);
    if (row !== last) {
      const v = (focusAt(t + 0.002) - focusAt(t - 0.002)) / 0.004; // rows per second
      add(t, 'spinTick', {row, v: +v.toFixed(2)});
      last = row;
    }
  }
}
add(FREE.spin - 0.08, 'spinUp', {dur: FREE.land - FREE.spin + 0.08});
add(FREE.spin, 'busy', {until: FREE.zero});
add(FREE.zero, 'zero');
add(FREE.zero, 'celebrate', {big: 1});
add(FREE.out, 'dive', {dur: 0.42});
// 4. Offline
add(OFF.card, 'cardUp');
'No Wi-Fi?'.split('').forEach((ch, i) => ch.trim() && add(OFF.ask + 0.06 + i * 0.045, 'letter', {i, n: 9}));
add(OFF.click, 'click');
add(OFF.click + 0.05, 'toggleOff');
OFF.drop.forEach((t, i) => add(t, 'arcDrop', {i}));
add(OFF.slash, 'slash');
add(OFF.prompt, 'bubble', {side: 1});
[0, 1, 2].forEach((i) => add(OFF.busy + 0.03 + i * 0.085, 'dot', {i}));
add(OFF.busy, 'busy', {until: OFF.done});
add(OFF.reply, 'bubble', {side: -1});
[0, 1, 2].forEach((i) => add(OFF.reply + 0.1 + i * 0.12, 'line', {i}));
add(OFF.still + 0.02, 'word', {i: 0});
add(OFF.still + 0.12, 'word', {i: 1});
add(OFF.done, 'celebrate', {big: 0});
add(OFF.done + 0.06, 'check');
// 5. Local
add(LOCAL.pull, 'pullBack', {dur: LOCAL.pullDur});
['Runs', 'on', 'your', 'Mac.'].forEach((_, i) => add(LOCAL.caption + 0.04 + i * 0.09, 'capWord', {i}));
add(LOCAL.cloud, 'cloudUp');
add(LOCAL.snip, 'snip');
add(LOCAL.snip + 0.12, 'cloudAway', {dur: LOCAL.gone - LOCAL.snip});
// 6. Private
['Nothing', 'leaves', 'your', 'Mac.'].forEach((_, i) => add(PRIV.caption + 0.04 + i * 0.08, 'capWord', {i}));
add(PRIV.watcher, 'watcher');
[0, 0.04, 0.07, 0.1].forEach((d, i) => add(PRIV.rise + d, 'chipUp', {i}));
add(PRIV.dome, 'dome');
CHIP_HIT.forEach((h, i) => add(h.t, 'bounce', {i, x: h.x}));
add(PRIV.catch, 'catch');
add(PRIV.catch + 0.06, 'blink');
add(PRIV.lock, 'lockUp');
add(PRIV.click, 'lock');
add(PRIV.click, 'celebrate', {big: 0});
// 7. End
add(END.launch, 'unlock');
add(END.launch, 'launch', {dur: END.land - END.launch});
add(END.land, 'land');
add(END.halo, 'halo');
END.letters.forEach((t, i) => add(t, 'key', {i, last: i === END.letters.length - 1}));
'Coming soon to macOS'.split(' ').forEach((_, i) => add(END.tagline + 0.04 + i * 0.075, 'tagWord', {i}));
add(END.glint, 'glint');
END.triad.forEach((t, i) => add(t, 'triad', {i}));

// 8. Impact frames: the deep hit, on the same frame as the picture's negative
IMPACTS.forEach((imp) => add(imp.t, 'impact', {size: imp.size, at: imp.at}));
// 9. The loop: the end card leaves and the first frame comes back; a rising suck into the cut
add(END.loop, 'loopOut', {dur: LOOP});

// curves at 240 Hz
const N = Math.round(FILM * 240);
const cur: number[][] = [];
const cam: number[][] = [];
const zoom: number[] = [];
const stg: number[] = [];
const whl: number[] = [];
for (let i = 0; i < N; i++) {
  const t = i / 240;
  const p = poseAt(t);
  cur.push([+p.x.toFixed(2), +p.y.toFixed(2), +p.k.toFixed(3)]);
  const c = camAt(t);
  cam.push([+c.x.toFixed(2), +c.y.toFixed(2)]);
  zoom.push(+zoomAt(t).toFixed(4));
  stg.push(+stage(t).s.toFixed(5));
  whl.push(+focusAt(t).toFixed(5));
}
ev.sort((a, b) => a.t - b.t);
process.stdout.write(JSON.stringify({film: FILM, w: W, h: H, rate: 240, events: ev, cursor: cur, camera: cam, zoom, stage: stg, wheel: whl}));
