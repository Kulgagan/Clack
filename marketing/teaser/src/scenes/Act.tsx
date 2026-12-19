// Act.tsx (2.0-5.3 s, iris): "Just ask." over a carousel of four things the buddy does on its own:
// flips a setting, types, drags a file where it goes, and circles the answer on a chart. One card a
// half-second, each ending in a small reward (the switch lands, the text appears, the folder gulps,
// the circle closes). Each card is a whip-pan away from the last, so the camera itself sets the beat.
import React from 'react';
import {css, mix, Theme, WHITE} from '../lib/color';
import {clamp, E, lerp, prog, rng, spring} from '../lib/ease';
import {SERIF} from '../lib/font';
import {ACT, CARD_X, CARD_Y} from '../timeline';
import {by} from '../format';

export const CARD = by({w: 940, h: 440, r: 56}, {w: 1000, h: 430, r: 56});
export const U = by(1.12, 1.2); // card content scale

const Card: React.FC<{cx: number; cy: number; th: Theme; children: React.ReactNode; tilt?: number}> = ({
  cx,
  cy,
  th,
  children,
  tilt = 0,
}) => (
  <div
    style={{
      position: 'absolute',
      left: cx - CARD.w / 2,
      top: cy - CARD.h / 2,
      width: CARD.w,
      height: CARD.h,
      borderRadius: CARD.r,
      background: `linear-gradient(170deg, rgba(255,255,255,0.94) 0%, rgba(255,255,255,0.78) 100%)`,
      boxShadow: `0 40px 90px ${css(mix(th.accent, WHITE, 0.15), 0.26)}, 0 6px 18px ${css(th.accent, 0.08)}, inset 0 2px 0 rgba(255,255,255,1), inset 0 -2px 6px ${css(th.accent, 0.05)}`,
      transform: `rotate(${tilt}deg)`,
    }}
  >
    <div style={{position: 'absolute', left: CARD.w / 2, top: CARD.h / 2, transform: `scale(${U})`}}>{children}</div>
  </div>
);

const abs = (x: number, y: number, extra?: React.CSSProperties): React.CSSProperties => ({
  position: 'absolute',
  left: x,
  top: y,
  ...extra,
});

// ---- card A: a switch ---------------------------------------------------------------------------
export const TOGGLE = {x: 250, y: 0, w: 168, h: 96};
export const toggleOn = (t: number) => spring(t - ACT.aClick - 0.03, 0.34, 0.62);
const CardA: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  const on = toggleOn(t);
  const knobR = TOGGLE.h / 2 - 8;
  const travel = TOGGLE.w - TOGGLE.h;
  const knobX = TOGGLE.x - TOGGLE.w / 2 + TOGGLE.h / 2 + travel * on;
  const squash = 1 + 0.18 * Math.sin(Math.PI * clamp(on));
  const track = mix(mix(th.ink, WHITE, 0.86), th.accent, clamp(on));
  return (
    <>
      <div
        style={abs(-330, -48, {
          width: 96,
          height: 96,
          borderRadius: 30,
          background: `linear-gradient(155deg, ${css(mix(th.accent, WHITE, 0.3))}, ${css(th.accent)})`,
        })}
      >
        <svg viewBox="0 0 100 100" width={96} height={96}>
          <path d="M62 24 A30 30 0 1 0 78 64 A24 24 0 1 1 62 24 Z" fill="#fff" />
        </svg>
      </div>
      <div style={abs(-206, 0, {transform: 'translateY(-54%)', fontFamily: SERIF, fontSize: 64, color: css(th.ink), letterSpacing: '-0.01em'})}>
        Focus
      </div>
      <div
        style={abs(TOGGLE.x - TOGGLE.w / 2, TOGGLE.y - TOGGLE.h / 2, {
          width: TOGGLE.w,
          height: TOGGLE.h,
          borderRadius: TOGGLE.h / 2,
          background: css(track),
          boxShadow: `inset 0 2px 6px rgba(0,0,0,${0.1 - 0.05 * on})`,
        })}
      />
      <div
        style={abs(knobX - knobR * squash, TOGGLE.y - knobR, {
          width: knobR * 2 * squash,
          height: knobR * 2,
          borderRadius: knobR,
          background: '#fff',
          boxShadow: '0 4px 10px rgba(0,0,0,0.16), 0 1px 2px rgba(0,0,0,0.1)',
        })}
      />
    </>
  );
};

// ---- card B: a field, typed into ------------------------------------------------------------------
export const FIELD = {x: 0, y: 0, w: 720, h: 128, textX: -238};
export const typedCount = (t: number) => clamp(Math.floor((t - ACT.bType) / ACT.bRate) + 1, 0, ACT.bText.length);
const CardB: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  const focus = spring(t - ACT.bClick, 0.3, 0.8);
  const n = t < ACT.bType ? 0 : typedCount(t);
  const caretOn = n < ACT.bText.length || Math.floor((t - ACT.bType) * 3.2) % 2 === 0;
  const ring = mix(th.accent, WHITE, 0.35);
  return (
    <>
      <div
        style={abs(-FIELD.w / 2, -FIELD.h / 2, {
          width: FIELD.w,
          height: FIELD.h,
          borderRadius: FIELD.h / 2,
          background: 'rgba(255,255,255,0.9)',
          boxShadow: `0 0 0 ${lerp(2, 7, focus)}px ${css(ring, lerp(0.25, 0.55, focus))}, inset 0 2px 5px rgba(0,0,0,0.06)`,
        })}
      />
      <svg viewBox="0 0 100 100" width={64} height={64} style={abs(-FIELD.w / 2 + 44, -32)}>
        <circle cx={43} cy={43} r={24} fill="none" stroke={css(th.accent)} strokeWidth={9} />
        <path d="M61 61 L82 82" stroke={css(th.accent)} strokeWidth={10} strokeLinecap="round" />
      </svg>
      <div
        style={abs(FIELD.textX, 0, {
          transform: 'translateY(-52%)',
          fontFamily: SERIF,
          fontSize: 60,
          whiteSpace: 'pre',
          color: css(th.ink),
          letterSpacing: '-0.01em',
        })}
      >
        {n === 0 ? <span style={{color: css(th.ink, 0.28 * (1 - focus))}}>Search</span> : null}
        {Array.from(ACT.bText.slice(0, n)).map((ch, i) => {
          const age = t - (ACT.bType + i * ACT.bRate);
          const p = E.out(prog(age, 0, 0.12));
          return (
            <span key={i} style={{display: 'inline-block', opacity: p, transform: `translateY(${(1 - p) * 10}px)`}}>
              {ch === ' ' ? '\u00A0' : ch}
            </span>
          );
        })}
        <span
          style={{
            display: 'inline-block',
            width: 4,
            height: 62,
            marginLeft: 3,
            verticalAlign: '-12px',
            borderRadius: 2,
            background: css(th.accent),
            opacity: t > ACT.bClick + 0.02 && caretOn ? 1 : 0,
          }}
        />
      </div>
    </>
  );
};

// ---- card C: a photo dragged into a folder ----------------------------------------------------------
export const PHOTO = {x: -215, y: -8, w: 230, h: 172};
export const FOLDER = {x: 230, y: 12, w: 250, h: 190};
const Photo: React.FC<{w: number; h: number; th: Theme}> = ({w, h, th}) => (
  <svg viewBox="0 0 230 172" width={w} height={h} style={{borderRadius: 22, overflow: 'hidden', display: 'block'}}>
    <defs>
      <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor={css(mix(th.accent, WHITE, 0.72))} />
        <stop offset="1" stopColor={css(mix(th.accent, WHITE, 0.92))} />
      </linearGradient>
    </defs>
    <rect width={230} height={172} fill="url(#sky)" />
    <circle cx={160} cy={58} r={22} fill={css(mix([255, 196, 120], WHITE, 0.2))} />
    <path d="M0 140 C 50 92, 90 96, 130 128 C 160 108, 200 100, 230 120 L230 172 L0 172 Z" fill={css(mix(th.accent, WHITE, 0.45))} />
    <path d="M0 156 C 60 130, 120 136, 230 150 L230 172 L0 172 Z" fill={css(th.accent, 0.85)} />
  </svg>
);
export const dragPos = (t: number) => {
  const k = E.move(prog(t, ACT.cGrab + 0.04, ACT.cDrop));
  const a = {x: PHOTO.x, y: PHOTO.y};
  const b = {x: FOLDER.x, y: FOLDER.y - 10};
  // a little arc up and over
  const c = {x: (a.x + b.x) / 2, y: Math.min(a.y, b.y) - 130};
  const m = 1 - k;
  return {x: m * m * a.x + 2 * m * k * c.x + k * k * b.x, y: m * m * a.y + 2 * m * k * c.y + k * k * b.y, k};
};
const CardC: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  const p = dragPos(t);
  const lifted = spring(t - ACT.cGrab, 0.25, 0.7) * (1 - E.in(prog(t, ACT.cDrop, ACT.cDrop + 0.1)));
  const gone = E.in(prog(t, ACT.cDrop, ACT.cDrop + 0.14));
  const open = clamp(prog(t, ACT.cGrab + 0.1, ACT.cDrop - 0.04)) * (1 - prog(t, ACT.cDrop, ACT.cDrop + 0.12));
  const gulp = t > ACT.cDrop ? Math.sin(Math.min(1, (t - ACT.cDrop) / 0.3) * Math.PI * 2.5) * Math.exp(-(t - ACT.cDrop) / 0.12) : 0;
  const s = (1 + 0.06 * lifted) * (1 - 0.7 * gone);
  const fd = css(mix(th.accent, WHITE, 0.15));
  const fb = css(mix(th.accent, WHITE, 0.45));
  return (
    <>
      {/* folder back */}
      <div
        style={abs(FOLDER.x - FOLDER.w / 2, FOLDER.y - FOLDER.h / 2, {
          width: FOLDER.w,
          height: FOLDER.h,
          transform: `scale(${1 + 0.06 * gulp}, ${1 - 0.05 * gulp})`,
          transformOrigin: '50% 100%',
        })}
      >
        <div style={abs(0, 0, {width: FOLDER.w * 0.42, height: 40, borderRadius: '16px 16px 0 0', background: fb})} />
        <div style={abs(0, 22, {width: FOLDER.w, height: FOLDER.h - 22, borderRadius: 22, background: fb})} />
      </div>
      {/* the photo */}
      <div
        style={abs(p.x - PHOTO.w / 2, p.y - PHOTO.h / 2, {
          width: PHOTO.w,
          height: PHOTO.h,
          transform: `scale(${s}) rotate(${-4 * lifted + 6 * Math.sin(Math.PI * p.k)}deg)`,
          opacity: 1 - gone,
          boxShadow: `0 ${10 + 26 * lifted}px ${24 + 40 * lifted}px ${css(th.accent, 0.18 + 0.12 * lifted)}`,
          borderRadius: 22,
          border: '5px solid #fff',
        })}
      >
        <Photo w={PHOTO.w - 10} h={PHOTO.h - 10} th={th} />
      </div>
      {/* folder front flap, tipping open while the photo is over it */}
      <div
        style={abs(FOLDER.x - FOLDER.w / 2, FOLDER.y - FOLDER.h / 2 + 52, {
          width: FOLDER.w,
          height: FOLDER.h - 52,
          borderRadius: 22,
          background: `linear-gradient(170deg, ${fd}, ${css(th.accent)})`,
          transform: `perspective(600px) rotateX(${-28 * open}deg) scale(${1 + 0.06 * gulp}, ${1 - 0.05 * gulp})`,
          transformOrigin: '50% 100%',
          boxShadow: `inset 0 2px 0 rgba(255,255,255,0.35)`,
        })}
      />
    </>
  );
};

// ---- card D: a chart; the buddy circles the answer -----------------------------------------------
export const BARS = [118, 176, 142, 262, 160];
export const BAR = {w: 78, gap: 46, base: 168};
export const barX = (i: number) => (i - 2) * (BAR.w + BAR.gap);
export const RING = {cx: barX(3), cy: BAR.base - BARS[3] / 2 - 6, rx: 92, ry: 172};
const R = rng(42);
const JIT = Array.from({length: 64}, () => R() * 2 - 1);
/** A hand-drawn loop around the tallest bar (rough.js style: wobbly, overshooting its start). */
export const ringPoint = (u: number) => {
  // u 0..1 along the stroke: 1.12 turns, starting upper right
  const a = -Math.PI * 0.32 + u * Math.PI * 2 * 1.12;
  const wob = 1 + 0.035 * JIT[Math.floor(u * 40) % 64] * Math.sin(u * 9);
  const drift = 1 + 0.07 * u;
  return {
    x: RING.cx + Math.cos(a) * RING.rx * wob * drift,
    y: RING.cy + Math.sin(a) * RING.ry * wob * (1 - 0.03 * u),
  };
};
const ringPath = (() => {
  const n = 90;
  const pts = Array.from({length: n + 1}, (_, i) => ringPoint(i / n));
  return `M${pts.map((p) => `${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' L')}`;
})();
export const ringDrawn = (t: number) => E.move(prog(t, ACT.dCircle, ACT.dCircle + ACT.dCircleDur));
const CardD: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  const drawn = ringDrawn(t);
  const lit = spring(t - ACT.dCircle - ACT.dCircleDur, 0.3, 0.6);
  const grow = (i: number) => E.out(prog(t, ACT.pan[3] + 0.1 + i * 0.03, ACT.pan[3] + 0.5 + i * 0.03));
  return (
    <>
      <div style={abs(-370, BAR.base + 2, {width: 740, height: 3, borderRadius: 2, background: css(th.ink, 0.1)})} />
      {BARS.map((h, i) => {
        const hh = h * lerp(0.55, 1, grow(i));
        const best = i === 3;
        const c = best ? mix(mix(th.accent, WHITE, 0.45), th.accent, lit) : mix(th.accent, WHITE, 0.72);
        return (
          <div
            key={i}
            style={abs(barX(i) - BAR.w / 2, BAR.base - hh, {
              width: BAR.w,
              height: hh,
              borderRadius: '20px 20px 8px 8px',
              background: css(c),
            })}
          />
        );
      })}
      <svg width={1} height={1} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}>
        <path
          d={ringPath}
          pathLength={1}
          fill="none"
          stroke={css(mix(th.accent, th.ink, 0.15))}
          strokeWidth={9}
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeDasharray={`${drawn} 1`}
          opacity={drawn > 0 ? 0.92 : 0}
        />
      </svg>
    </>
  );
};

export const Act: React.FC<{t: number; th: Theme[]}> = ({t, th}) => {
  if (t < ACT.pan[0] - 0.1 || t > ACT.out + 0.6) return null;
  const T = th[1];
  return (
    <>
      <Card cx={CARD_X(0)} cy={CARD_Y} th={T}>
        <CardA t={t} th={T} />
      </Card>
      <Card cx={CARD_X(1)} cy={CARD_Y} th={T}>
        <CardB t={t} th={T} />
      </Card>
      <Card cx={CARD_X(2)} cy={CARD_Y} th={T}>
        <CardC t={t} th={T} />
      </Card>
      <Card cx={CARD_X(3)} cy={CARD_Y} th={T}>
        <CardD t={t} th={T} />
      </Card>
    </>
  );
};
