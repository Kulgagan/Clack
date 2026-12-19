// Private.tsx (15.1-17.2 s, lime): your things (a message, a photo, a document, a location) lift off
// the screen toward a watching cloud; a shield springs up over the Mac and they bounce off it, the eye
// closes, and they're pulled back in. Then a lock rises over the screen with the buddy as its keyhole
// and the shackle snaps shut. "Nothing leaves your Mac."
import React from 'react';
import {impactAt} from '../parts/Impact';
import {css, mix, Theme, WHITE} from '../lib/color';
import {bezier, clamp, E, lerp, prog, rng, spring} from '../lib/ease';
import {END, PRIV} from '../timeline';
import {DISPLAY, DISPLAY_H, stage, stageBlur, S_FINAL} from './Local';
import {by} from '../format';

export const LOCK = {x: DISPLAY.cx, y: DISPLAY.cy + 34, w: 214, h: 172, shW: 128, shH: 122, sh: 30};
/** The shackle's lift in px: open at first, snapped shut at the click, open again at the launch. */
export const shackleLift = (t: number) => {
  const close = spring(t - PRIV.click, 0.28, 0.5);
  const reopen = spring(t - END.launch, 0.26, 0.55);
  return lerp(58, 0, close) + 58 * reopen;
};
export const lockIn = (t: number) => spring(t - PRIV.lock, 0.4, 0.68);

// the shield: the upper half of an ellipse standing on the display's bottom edge
export const DOME = {cx: DISPLAY.cx, cy: DISPLAY.cy + DISPLAY_H / 2, rx: by(515, 560), ry: by(640, 470)};
const domeY = (x: number) => DOME.cy - DOME.ry * Math.sqrt(Math.max(0, 1 - ((x - DOME.cx) / DOME.rx) ** 2));
export const WATCHER = {x: DISPLAY.cx, y: by(300, 84)};

type Chip = {kind: 'msg' | 'photo' | 'doc' | 'pin'; x: number; r: number; d: number};
const CHIP_X = by([300, 460, 620, 780], [690, 860, 1060, 1230]);
const CHIPS: Chip[] = [
  {kind: 'msg', x: CHIP_X[0], r: -10, d: 0},
  {kind: 'photo', x: CHIP_X[1], r: 6, d: 0.04},
  {kind: 'doc', x: CHIP_X[2], r: -5, d: 0.07},
  {kind: 'pin', x: CHIP_X[3], r: 9, d: 0.1},
];
export const CHIP_HIT = CHIPS.map((c) => ({x: c.x, y: domeY(c.x) + 62, t: PRIV.bounce + c.d * 0.5}));
const R = rng(99);
const PH = CHIPS.map(() => R() * 6.28);
const rising = bezier(0.25, 0.62, 0.55, 1);

const ChipGlyph: React.FC<{kind: Chip['kind']; c: string}> = ({kind, c}) => {
  switch (kind) {
    case 'msg':
      return <path d="M22 30 Q22 22 30 22 L70 22 Q78 22 78 30 L78 58 Q78 66 70 66 L44 66 L30 78 L32 66 L30 66 Q22 66 22 58 Z" fill={c} />;
    case 'photo':
      return (
        <g>
          <rect x={20} y={24} width={60} height={52} rx={10} fill={c} />
          <circle cx={62} cy={40} r={6} fill="#fff" />
          <path d="M24 70 L42 50 L56 64 L64 56 L76 70 Z" fill="#fff" opacity={0.9} />
        </g>
      );
    case 'doc':
      return (
        <g>
          <path d="M28 18 L60 18 L74 32 L74 82 L28 82 Z" fill={c} />
          <path d="M36 44 L66 44 M36 54 L66 54 M36 64 L56 64" stroke="#fff" strokeWidth={5} strokeLinecap="round" />
        </g>
      );
    case 'pin':
      return (
        <g>
          <path d="M50 84 C 40 68, 28 58, 28 42 A22 22 0 1 1 72 42 C 72 58, 60 68, 50 84 Z" fill={c} />
          <circle cx={50} cy={42} r={8} fill="#fff" />
        </g>
      );
  }
};

const cloudPath = 'M30 78 C10 78 4 58 18 48 C14 28 36 16 52 26 C60 8 92 8 100 30 C118 26 132 42 124 58 C138 66 130 82 114 80 Z';

export const Private: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  if (t < PRIV.rise - 0.05 || t > END.launch + 0.45) return null;
  const g = stage(t);
  const k = g.s / S_FINAL;
  const fadeAway = 1 - E.in(prog(t, END.launch + 0.12, END.launch + 0.4));
  const deep = mix(th.accent, th.ink, 0.22);
  const li = lockIn(t);
  const lift = shackleLift(t);
  // on the click's impact frames the lock goes dark, so the negative shows it white (a light lock on a
  // light screen would vanish in black and white)
  const imp = impactAt(t);
  const lockHit = imp.at === 'lock' && imp.mode !== null;
  const clickGlow = spring(t - PRIV.click, 0.5, 0.9) * (1 - prog(t, PRIV.click + 0.25, PRIV.out));
  const src = {x: DISPLAY.cx, y: DISPLAY.cy - 60};
  const blur = g.push * 10 + stageBlur(t);

  // the watcher: a cloud with an eye, which closes once your things are back
  const wIn = spring(t - PRIV.watcher, 0.42, 0.75);
  const wOut = E.in(prog(t, PRIV.catch + 0.14, PRIV.catch + 0.5));
  const lid = E.move(prog(t, PRIV.catch + 0.02, PRIV.catch + 0.16));
  // the shield
  const dIn = spring(t - PRIV.dome, 0.36, 0.62);
  const dOut = E.in(prog(t, PRIV.lock - 0.05, PRIV.lock + 0.3));
  const hit = Math.exp(-Math.max(0, t - PRIV.bounce) / 0.12) * (t >= PRIV.bounce ? 1 : 0);
  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        transformOrigin: '0 0',
        transform: `translate(${g.cx}px, ${g.cy}px) scale(${k}) translate(${-DISPLAY.cx}px, ${-DISPLAY.cy}px)`,
        opacity: fadeAway,
        filter: blur > 0.4 ? `blur(${blur.toFixed(2)}px)` : undefined,
      }}
    >
      {/* the watcher */}
      {wIn > 0.003 && wOut < 1 ? (
        <svg width={1} height={1} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible', opacity: clamp(wIn * 1.6) * (1 - wOut)}}>
          <g transform={`translate(${WATCHER.x} ${WATCHER.y - wOut * 40}) scale(${1.45 * (0.7 + 0.3 * wIn)}) translate(-70 -50)`}>
            <path d={cloudPath} fill="rgba(255,255,255,0.96)" stroke={css(mix(th.ink, WHITE, 0.55))} strokeWidth={5} strokeLinejoin="round" />
            <g transform={`translate(70 52) scale(1 ${1 - 0.92 * lid})`}>
              <path d="M-26 0 Q0 -20 26 0 Q0 20 -26 0 Z" fill="#fff" stroke={css(mix(th.ink, WHITE, 0.35))} strokeWidth={4} />
              <circle cx={Math.sin(t * 6) * 3} cy={0} r={8} fill={css(mix(th.ink, WHITE, 0.2))} />
            </g>
          </g>
        </svg>
      ) : null}

      {/* the shield */}
      {dIn > 0.003 && dOut < 1 ? (
        <svg width={1} height={1} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible', opacity: (1 - dOut)}}>
          <defs>
            <radialGradient id="domeFill" cx="50%" cy="100%" r="100%">
              <stop offset="0" stopColor={css(mix(th.accent, WHITE, 0.6))} stopOpacity={0.05} />
              <stop offset="0.8" stopColor={css(mix(th.accent, WHITE, 0.5))} stopOpacity={0.16 + 0.2 * hit} />
              <stop offset="1" stopColor={css(mix(th.accent, WHITE, 0.3))} stopOpacity={0.3 + 0.3 * hit} />
            </radialGradient>
            <filter id="domeGlow" x="-20%" y="-20%" width="140%" height="140%">
              <feGaussianBlur stdDeviation={10} />
            </filter>
          </defs>
          <g transform={`translate(${DOME.cx} ${DOME.cy}) scale(${0.92 + 0.08 * dIn}, ${dIn}) translate(${-DOME.cx} ${-DOME.cy})`}>
            <path
              d={`M${DOME.cx - DOME.rx} ${DOME.cy} A${DOME.rx} ${DOME.ry} 0 0 1 ${DOME.cx + DOME.rx} ${DOME.cy} Z`}
              fill="url(#domeFill)"
            />
            <path
              d={`M${DOME.cx - DOME.rx} ${DOME.cy} A${DOME.rx} ${DOME.ry} 0 0 1 ${DOME.cx + DOME.rx} ${DOME.cy}`}
              fill="none"
              stroke={css(mix(th.accent, WHITE, 0.2))}
              strokeWidth={16 + 10 * hit}
              filter="url(#domeGlow)"
              opacity={0.55 + 0.45 * hit}
            />
            <path
              d={`M${DOME.cx - DOME.rx} ${DOME.cy} A${DOME.rx} ${DOME.ry} 0 0 1 ${DOME.cx + DOME.rx} ${DOME.cy}`}
              fill="none"
              stroke={css(deep)}
              strokeWidth={5}
              opacity={0.8}
            />
          </g>
        </svg>
      ) : null}

      {/* your things: up toward the watcher, off the shield, and back in */}
      {CHIPS.map((c, i) => {
        const h = CHIP_HIT[i];
        const t0 = PRIV.rise + c.d;
        if (t < t0) return null;
        const up = rising(prog(t, t0, h.t));
        const knock = E.out(prog(t, h.t, h.t + 0.16));
        const back = E.in(prog(t, PRIV.catch + c.d * 0.4, PRIV.catch + c.d * 0.4 + 0.28));
        if (back >= 1) return null;
        const fx = Math.sin(t * 3 + PH[i]) * 3;
        let x = lerp(src.x, h.x, up) + fx;
        let y = lerp(src.y, h.y, up) + 70 * knock;
        x = lerp(x, src.x, back);
        y = lerp(y, src.y + 40, back);
        const squash = t >= h.t ? 1 - 0.22 * Math.sin(Math.PI * clamp((t - h.t) / 0.14)) : 1;
        const s = lerp(lerp(0.45, 1, up), 0.3, back);
        const size = 112;
        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              left: x - size / 2,
              top: y - size / 2,
              width: size,
              height: size,
              borderRadius: 30,
              background: 'linear-gradient(165deg, rgba(255,255,255,0.97), rgba(255,255,255,0.86))',
              boxShadow: `0 16px 40px ${css(th.accent, 0.25)}`,
              transform: `scale(${s * (2 - squash)}, ${s * squash}) rotate(${c.r * up}deg)`,
              opacity: clamp(up * 3) * (1 - back * 0.8),
              filter: back > 0.05 ? `blur(${back * 6}px)` : undefined,
            }}
          >
            <svg viewBox="0 0 100 100" width={size} height={size}>
              <ChipGlyph kind={c.kind} c={css(deep)} />
            </svg>
          </div>
        );
      })}

      {/* the lock */}
      {li > 0.002 ? (
        <div
          style={{
            position: 'absolute',
            left: LOCK.x,
            top: LOCK.y,
            transform: `translate(-50%, -50%) scale(${0.55 + 0.45 * li})`,
            opacity: clamp(li * 1.8),
            filter: li < 0.5 ? `blur(${(0.5 - li) * 16}px)` : undefined,
          }}
        >
          <div
            style={{
              position: 'absolute',
              left: -200,
              top: -200,
              width: 400,
              height: 400,
              borderRadius: '50%',
              background: `radial-gradient(circle closest-side, ${css(mix(th.accent, WHITE, 0.3), 0.7)}, ${css(th.accent, 0)})`,
              opacity: clickGlow,
              transform: `scale(${0.7 + 0.6 * clickGlow})`,
            }}
          />
          <svg width={1} height={1} style={{position: 'absolute', overflow: 'visible'}}>
            <path
              d={`M${-LOCK.shW / 2} ${-LOCK.h / 2 + 30} L${-LOCK.shW / 2} ${-LOCK.h / 2 - LOCK.shH + LOCK.shW / 2} A${LOCK.shW / 2} ${LOCK.shW / 2} 0 0 1 ${LOCK.shW / 2} ${-LOCK.h / 2 - LOCK.shH + LOCK.shW / 2} L${LOCK.shW / 2} ${-LOCK.h / 2 + 30}`}
              fill="none"
              stroke={lockHit ? css(th.ink) : css(mix(th.accent, th.ink, 0.1))}
              strokeWidth={LOCK.sh}
              strokeLinecap="round"
              transform={`translate(0 ${-lift})`}
            />
          </svg>
          <div
            style={{
              position: 'absolute',
              left: -LOCK.w / 2,
              top: -LOCK.h / 2,
              width: LOCK.w,
              height: LOCK.h,
              borderRadius: 44,
              background: lockHit ? css(th.ink) : 'linear-gradient(165deg, rgba(255,255,255,0.99), rgba(255,255,255,0.9))',
              boxShadow: `0 26px 60px ${css(th.accent, 0.32)}, inset 0 -6px 16px ${css(th.accent, 0.12)}, inset 0 2px 0 #fff`,
            }}
          />
        </div>
      ) : null}
    </div>
  );
};
