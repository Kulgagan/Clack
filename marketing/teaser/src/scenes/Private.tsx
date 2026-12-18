// Private.tsx (9.6-11.3 s, mint): your things lift off the screen as if to leave, and are pulled back
// in; a lock rises over the display and its shackle snaps shut with the buddy as the keyhole.
// Nothing is said: the lock is the oldest privacy sign there is.
import React from 'react';
import {css, mix, Theme, WHITE} from '../lib/color';
import {clamp, E, lerp, prog, rng, spring} from '../lib/ease';
import {END, PRIV} from '../timeline';
import {DISPLAY, stage, stageBlur, S_FINAL} from './Local';

export const LOCK = {x: DISPLAY.cx, y: DISPLAY.cy + 34, w: 214, h: 172, shW: 128, shH: 122, sh: 30};
/** The shackle's lift in px: open at first, snapped shut at the click, open again at the launch. */
export const shackleLift = (t: number) => {
  const close = spring(t - PRIV.click, 0.28, 0.5);
  const reopen = spring(t - END.launch, 0.26, 0.55);
  return lerp(58, 0, close) + 58 * reopen;
};
export const lockIn = (t: number) => spring(t - PRIV.lock, 0.4, 0.68);

type Chip = {kind: 'msg' | 'photo' | 'doc' | 'pin'; x: number; y: number; r: number; d: number};
const CHIPS: Chip[] = [
  {kind: 'msg', x: 660, y: 150, r: -10, d: 0},
  {kind: 'photo', x: 860, y: 96, r: 6, d: 0.05},
  {kind: 'doc', x: 1066, y: 104, r: -5, d: 0.09},
  {kind: 'pin', x: 1262, y: 158, r: 9, d: 0.13},
];
const R = rng(99);
const PH = CHIPS.map(() => R() * 6.28);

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

export const Private: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  if (t < PRIV.rise - 0.05 || t > END.launch + 0.45) return null;
  const g = stage(t);
  const k = g.s / S_FINAL;
  const fadeAway = 1 - E.in(prog(t, END.launch + 0.12, END.launch + 0.4));
  const deep = css(mix(th.accent, th.ink, 0.08));
  const li = lockIn(t);
  const lift = shackleLift(t);
  const clickGlow = spring(t - PRIV.click, 0.5, 0.9) * (1 - prog(t, PRIV.click + 0.25, PRIV.out));
  const src = {x: DISPLAY.cx, y: DISPLAY.cy - 40};
  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        transformOrigin: '0 0',
        transform: `translate(${g.cx}px, ${g.cy}px) scale(${k}) translate(${-DISPLAY.cx}px, ${-DISPLAY.cy}px)`,
        opacity: fadeAway,
        filter: g.push > 0.02 || stageBlur(t) > 0.4 ? `blur(${(g.push * 10 + stageBlur(t)).toFixed(2)}px)` : undefined,
      }}
    >
      {/* your things, lifting off the screen and pulled back in */}
      {CHIPS.map((c, i) => {
        const up = E.out(prog(t, PRIV.rise + c.d, PRIV.rise + c.d + 0.34));
        const back = E.in(prog(t, PRIV.catch + c.d * 0.4, PRIV.catch + c.d * 0.4 + 0.24));
        if (up <= 0 || back >= 1) return null;
        const fx = Math.sin(t * 3 + PH[i]) * 4;
        const fy = Math.cos(t * 2.6 + PH[i]) * 5;
        const x = lerp(lerp(src.x, c.x, up), src.x, back) + fx;
        const y = lerp(lerp(src.y, c.y, up), src.y + 20, back) + fy;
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
              background: 'linear-gradient(165deg, rgba(255,255,255,0.97), rgba(255,255,255,0.85))',
              boxShadow: `0 16px 40px ${css(th.accent, 0.22)}`,
              transform: `scale(${s}) rotate(${c.r * up}deg)`,
              opacity: clamp(up * 2) * (1 - back * 0.8),
              filter: back > 0.05 ? `blur(${back * 6}px)` : undefined,
            }}
          >
            <svg viewBox="0 0 100 100" width={size} height={size}>
              <ChipGlyph kind={c.kind} c={deep} />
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
              stroke={css(mix(th.accent, WHITE, 0.12))}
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
              background: 'linear-gradient(165deg, rgba(255,255,255,0.99), rgba(255,255,255,0.88))',
              boxShadow: `0 26px 60px ${css(th.accent, 0.3)}, inset 0 -6px 16px ${css(th.accent, 0.1)}, inset 0 2px 0 #fff`,
            }}
          />
        </div>
      ) : null}
    </div>
  );
};
