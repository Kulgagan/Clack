// Backdrop.tsx: the two-tone ground (near-white above, the scene's tint below) with a big soft pool of
// light at the bottom, like the light the buddy casts. Scene changes don't cut: the next tint blooms
// out of a point (usually the buddy) as a soft-edged circle, so the colour itself carries the eye.
import React from 'react';
import {AbsoluteFill} from 'remotion';
import {css, Theme} from '../lib/color';
import {E, prog} from '../lib/ease';
import {H, W} from '../timeline';

export type Wash = {at: number; dur: number; theme: Theme; x: number; y: number; ellipse?: (t: number) => {rx: number; ry: number}};

const Ground: React.FC<{th: Theme; t: number; pool?: {x: number; y: number}}> = ({th, t, pool}) => {
  const px = pool?.x ?? 50 + Math.sin(t * 0.6) * 4;
  const py = pool?.y ?? 118;
  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(180deg, ${css(th.top)} 0%, ${css(th.top)} 18%, ${css(th.mid)} 52%, ${css(th.bottom)} 100%)`,
      }}
    >
      {/* the pool of light along the bottom */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 62% 58% at ${px}% ${py}%, ${css(th.pool, 0.95)} 0%, ${css(th.pool, 0.55)} 38%, ${css(th.pool, 0)} 72%)`,
        }}
      />
      {/* two slow, soft highlights for depth */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 38% 30% at ${18 + Math.sin(t * 0.5) * 5}% ${30 + Math.cos(t * 0.4) * 4}%, rgba(255,255,255,0.75) 0%, rgba(255,255,255,0) 70%),
          radial-gradient(ellipse 30% 26% at ${84 + Math.cos(t * 0.45) * 4}% ${42 + Math.sin(t * 0.55) * 5}%, ${css(th.soft, 0.22)} 0%, ${css(th.soft, 0)} 70%)`,
        }}
      />
    </AbsoluteFill>
  );
};

export const Backdrop: React.FC<{t: number; base: Theme; washes: Wash[]}> = ({t, base, washes}) => {
  // only the last finished wash and those running now need drawing
  let first = -1;
  for (let i = 0; i < washes.length; i++) if (t >= washes[i].at + washes[i].dur) first = i;
  const under = first >= 0 ? washes[first].theme : base;
  const live = washes.filter((w, i) => i > first && t > w.at);
  return (
    <AbsoluteFill>
      <Ground th={under} t={t} />
      {live.map((w, i) => {
        const p = E.whip(prog(t, w.at, w.at + w.dur));
        const F = 340; // soft edge
        const far = Math.max(
          Math.hypot(w.x, w.y),
          Math.hypot(W - w.x, w.y),
          Math.hypot(w.x, H - w.y),
          Math.hypot(W - w.x, H - w.y),
        );
        const r = p * (far + F);
        let mask = `radial-gradient(circle at ${w.x}px ${w.y}px, #000 ${Math.max(0, r - F)}px, rgba(0,0,0,0.5) ${Math.max(0, r - F * 0.45)}px, transparent ${r}px)`;
        if (w.ellipse) {
          const e = w.ellipse(t);
          mask = `radial-gradient(${e.rx}px ${e.ry}px at ${w.x}px ${w.y}px, #000 89%, transparent 100%)`;
        }
        return (
          <AbsoluteFill key={i} style={{WebkitMaskImage: mask, maskImage: mask}}>
            <Ground th={w.theme} t={t} />
          </AbsoluteFill>
        );
      })}
    </AbsoluteFill>
  );
};
