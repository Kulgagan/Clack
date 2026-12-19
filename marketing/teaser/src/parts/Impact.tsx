// Impact.tsx: impact frames, the manga/anime punctuation of a hit, kept minimal. On a hit:
//   - frames 1-2 (33 ms): a negative. The whole picture inverts to near-black with white forms, and a
//     few thin focus lines and one ring point at what was hit.
//   - frames 3-4 (33 ms): a positive. White ground, forms in the deep tint, a thin ring.
//   - then the picture comes back with a short shake (two or three swings, gone in about 120 ms) and a
//     zoom punch that springs back; a small pull-back just before the hit sets it up (anticipation).
//     The flash frames hold still at the punch's peak, so they stay crisp under the motion blur.
// One or two frames at 24-30 fps mostly go unidentified but still land as a jolt; 3-4 are seen. Ours is
// 2 + 2 at 60 fps (67 ms): felt more than read. Hits are snapped to 30 fps frames (pairs of 60 fps
// frames), so the 4-sample motion blur never mixes an impact frame with a normal one, and a 30 fps
// conversion keeps one negative and one positive.
import React from 'react';
import {clamp, E, prog, rng} from '../lib/ease';
import {H, IMPACTS, W} from '../timeline';

const F = 1 / 60;

export type ImpactKind = (typeof IMPACTS)[number]['at'];
export type ImpactState = {
  mode: 'neg' | 'pos' | null;
  size: number;
  at: ImpactKind | null;
  i: number;
  shake: {x: number; y: number};
  zoom: number;
  since: number;
};

export const impactAt = (t: number): ImpactState => {
  let st: ImpactState = {mode: null, size: 0, at: null, i: -1, shake: {x: 0, y: 0}, zoom: 1, since: -1};
  IMPACTS.forEach((imp, i) => {
    const s = t - imp.t;
    if (s < -0.14 || s > 0.5) return;
    const big = imp.size >= 0.5;
    let mode: ImpactState['mode'] = null;
    if (big) {
      if (s >= -1e-6 && s < 2 * F - 1e-6) mode = 'neg';
      else if (s >= 2 * F - 1e-6 && s < 4 * F - 1e-6) mode = 'pos';
    } else if (s >= -1e-6 && s < 2 * F - 1e-6) mode = 'pos';
    // anticipation: a 2 % pull-back in the 120 ms before. The flash frames hold still at the punch's
    // peak (so they stay crisp under the motion blur); then the punch springs back and the shake runs.
    const flash = (big ? 4 : 2) * F;
    const u = Math.max(0, s - flash);
    const pre = s < 0 ? 1 - 0.022 * imp.size * E.in(prog(s, -0.12, 0)) : 1;
    const punch = s >= 0 ? 1 + 0.07 * imp.size * Math.exp(-u / 0.085) * Math.cos(2 * Math.PI * 3.2 * u) : 1;
    const a = 22 * imp.size * (s >= flash - 1e-6 ? Math.exp(-u / 0.065) : 0);
    const shake = {x: a * Math.sin(2 * Math.PI * 23 * u + 0.6), y: a * 0.65 * Math.sin(2 * Math.PI * 17 * u + 1.9)};
    st = {mode, size: imp.size, at: imp.at, i, shake, zoom: pre * punch, since: s};
  });
  return st;
};

export const impactFilter = (mode: ImpactState['mode']) =>
  mode === 'neg'
    ? 'grayscale(1) invert(1) contrast(1.9) brightness(1.12)'
    : mode === 'pos'
      ? 'grayscale(1) contrast(2.6) brightness(1.1)'
      : undefined;

/** The focus lines and ring drawn over an impact frame. */
export const FocusLines: React.FC<{st: ImpactState; x: number; y: number; ink: string}> = ({st, x, y, ink}) => {
  if (!st.mode || st.size < 0.5) return null;
  const neg = st.mode === 'neg';
  const col = neg ? '#ffffff' : ink;
  const r = rng(1000 + st.i * 7);
  const n = 18;
  const r0 = 150 + 120 * st.size;
  const r1 = Math.hypot(W, H);
  const lines = Array.from({length: n}, (_, k) => {
    const a = ((k + r() * 0.6) / n) * Math.PI * 2;
    const inner = r0 * (1.05 + r() * 0.5);
    const w = 2 + r() * 5 * st.size;
    const c = Math.cos(a);
    const sn = Math.sin(a);
    const px = -sn;
    const py = c;
    const ax = x + c * inner;
    const ay = y + sn * inner;
    const bx = x + c * r1;
    const by = y + sn * r1;
    return `M${ax.toFixed(1)} ${ay.toFixed(1)} L${(bx + px * w).toFixed(1)} ${(by + py * w).toFixed(1)} L${(bx - px * w).toFixed(1)} ${(by - py * w).toFixed(1)} Z`;
  });
  return (
    <svg width={W} height={H} style={{position: 'absolute', left: 0, top: 0, pointerEvents: 'none'}}>
      <path d={lines.join(' ')} fill={col} opacity={neg ? 0.55 : 0.4} />
      <circle cx={x} cy={y} r={r0 * (neg ? 1 : 1.25)} fill="none" stroke={col} strokeWidth={neg ? 3 : 2.5} opacity={neg ? 0.9 : 0.8} />
    </svg>
  );
};

/** The duotone: the black of the black-and-white impact frame becomes the scene's deep tint (lighten
 * keeps white and lifts black to the tint), so a hit flashes in the cursor's own colour, not in black. */
export const ImpactTint: React.FC<{st: ImpactState; ink: string}> = ({st, ink}) =>
  st.mode ? <div style={{position: 'absolute', inset: 0, background: ink, mixBlendMode: 'lighten', pointerEvents: 'none'}} /> : null;

/** The punch-in's transform about the hit point, and the shake. */
export const impactTransform = (st: ImpactState, x: number, y: number) =>
  st.since < -0.14 || st.since > 0.5
    ? undefined
    : `translate(${st.shake.x.toFixed(2)}px, ${st.shake.y.toFixed(2)}px) translate(${x}px, ${y}px) scale(${st.zoom.toFixed(4)}) translate(${-x}px, ${-y}px)`;

export const impactBlur = (st: ImpactState) => clamp(Math.hypot(st.shake.x, st.shake.y) * 0.18, 0, 4);
