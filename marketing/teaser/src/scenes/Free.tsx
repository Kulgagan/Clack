// Free.tsx (5.1-8.1 s, rose): a picker wheel of what the same help costs elsewhere, stepping up a
// row at a time with the buddy as the selector, until it lands on Clack and the price rolls down to
// $0. The rows set the anchor (Tversky and Kahneman); the decelerating roll builds anticipation; zero
// is not just cheaper, it is a different category (the zero-price effect, Shampanier, Mazar and Ariely
// 2007). Then the camera dives through the hole in the 0 into the next scene.
import React from 'react';
import {css, mix, Theme, WHITE} from '../lib/color';
import {clamp, E, lerp, prog, spring} from '../lib/ease';
import {SERIF} from '../lib/font';
import {ACT, CARD_X, FREE, FREE_Y, ROLL, rollTimes, ROWS} from '../timeline';

export const WHEEL = {x: CARD_X(3), y: FREE_Y, row: 140, gap: 150};
const TIMES = rollTimes();

/** The wheel's focus: which row is centred (fractional while it moves). */
export const focusAt = (t: number) => {
  let f = lerp(-1.6, 0, E.out(prog(t, ACT.out + 0.04, ACT.out + 0.56)));
  for (let i = 0; i < 3; i++) f += E.snap(prog(t, FREE.steps[i], FREE.steps[i] + FREE.stepDur));
  f += t > FREE.steps[3] ? spring(t - FREE.steps[3], 0.52, 0.64) : 0;
  return f;
};

/** The 0 of "$0" on screen, relative to the wheel centre (measured from the render at 88 px). */
export const ZERO_OFF = {x: 215, y: -6.5};
export const ZERO_PX = 88;
// STIX Two Text's "0" (fontTools, units per em 1000); its counter is the hole the camera flies through
export const ZERO_PATH =
  'M247 -11Q187 -11 145.0 15.5Q103 42 77.0 88.0Q51 134 39.0 194.0Q27 254 27 320Q27 415 52.5 487.5Q78 560 127.5 601.0Q177 642 249 642Q314 642 363.0 603.5Q412 565 440.0 492.5Q468 420 468 317Q468 253 455.5 194.0Q443 135 416.5 89.0Q390 43 348.0 16.0Q306 -11 247 -11ZM247 25Q306 25 338.5 96.0Q371 167 371 311Q371 463 339.5 535.5Q308 608 246 608Q187 608 155.0 536.0Q123 464 123 315Q123 170 155.0 97.5Q187 25 247 25Z';
export const ZERO_C = {x: 247.5, y: 315.5}; // the glyph's centre, font units
export const ZERO_HOLE = {rx: 124, ry: 291.5}; // the counter's half-size, font units

/** The dive: 0..1 as the camera flies through the 0. */
export const diveAt = (t: number) => prog(t, FREE.out, FREE.out + 0.42);
/** The zoom through the 0: exponential, so the approach feels like steady flight. */
export const zoomAt = (t: number) => Math.exp(Math.log(140) * Math.pow(diveAt(t), 1.75));

const Price: React.FC<{t: number; th: Theme; size: number}> = ({t, th, size}) => {
  const dive = diveAt(t);
  if (t < TIMES[0]) {
    // before the roll: the buddy's own three dots, waiting
    return (
      <span style={{color: css(th.ink, 0.55)}}>
        $<span style={{letterSpacing: '0.06em'}}>···</span>
      </span>
    );
  }
  let j = 0;
  while (j + 1 < TIMES.length && t >= TIMES[j + 1]) j++;
  const gapT = j + 1 < TIMES.length ? TIMES[j + 1] - TIMES[j] : 0.1;
  const q = E.out(prog(t, TIMES[j], TIMES[j] + Math.min(0.075, gapT * 0.9)));
  const prev = j > 0 ? ROLL[j - 1] : null;
  const cur = ROLL[j];
  const zero = cur === 0;
  const pop = zero ? 1 + 0.28 * (1 - spring(t - FREE.zero, 0.36, 0.5)) : 1;
  const col = zero ? mix(th.accent, th.ink, 0.12) : th.ink;
  return (
    <span style={{position: 'relative', display: 'inline-block', transform: `scale(${pop})`, transformOrigin: '20% 60%', color: css(col)}}>
      <span style={{display: 'inline-block', opacity: 1 - E.out(prog(dive, 0, 0.35)), transform: `translateX(${-E.in(dive) * 300}px)`, filter: dive > 0 ? `blur(${dive * 24}px)` : undefined}}>$</span>
      <span style={{position: 'relative', display: 'inline-block', opacity: dive > 0 ? 0 : 1}}>
        <span style={{display: 'inline-block', transform: `translateY(${(1 - q) * 0.62 * size}px)`, opacity: q, filter: q < 0.98 ? `blur(${((1 - q) * 4).toFixed(2)}px)` : undefined}}>{cur}</span>
        {prev !== null && q < 1 ? (
          <span style={{position: 'absolute', left: 0, top: 0, transform: `translateY(${-q * 0.62 * size}px)`, opacity: 1 - q}}>{prev}</span>
        ) : null}
      </span>
    </span>
  );
};

export const Free: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  if (t < ACT.out - 0.05 || t > FREE.out + 0.5) return null;
  const f = focusAt(t);
  const fv = Math.abs(focusAt(t + 1 / 960) - focusAt(t - 1 / 960)) * 480; // rows per second
  const wheelBlur = ((fv * WHEEL.row) / 240) * 0.5; // px between sub-frames
  const dive = E.in(diveAt(t));
  const settle = E.out(prog(t, FREE.zero + 0.06, FREE.zero + 0.4)); // the others leave once it's $0
  return (
    <>
      <svg width={0} height={0} style={{position: 'absolute'}}>
        <defs>
          <filter id="wheelBlur" x="-10%" y="-60%" width="120%" height="220%">
            <feGaussianBlur stdDeviation={`0 ${wheelBlur.toFixed(2)}`} />
          </filter>
        </defs>
      </svg>
      {/* a soft glow behind the $0 as it lands */}
      <div
        style={{
          position: 'absolute',
          left: WHEEL.x + ZERO_OFF.x - 300,
          top: WHEEL.y + ZERO_OFF.y - 300,
          width: 600,
          height: 600,
          borderRadius: '50%',
          background: `radial-gradient(circle closest-side, ${css(mix(th.accent, WHITE, 0.35), 0.5)} 0%, ${css(mix(th.accent, WHITE, 0.35), 0.18)} 45%, ${css(th.accent, 0)} 100%)`,
          opacity: clamp(spring(t - FREE.zero, 0.5, 0.9)) * (1 - dive) * (1 - 0.4 * prog(t, FREE.zero + 0.2, FREE.out)),
          transform: `scale(${0.5 + 0.7 * spring(t - FREE.zero, 0.5, 0.75)})`,
        }}
      />
      {/* the picker's selection band: the buddy sits in it like a selector */}
      <div
        style={{
          position: 'absolute',
          left: WHEEL.x - 640,
          top: WHEEL.y - 66,
          width: 1280,
          height: 132,
          borderRadius: 66,
          background: 'linear-gradient(180deg, rgba(255,255,255,0.62), rgba(255,255,255,0.38))',
          boxShadow: `0 18px 50px ${css(th.accent, 0.1)}, inset 0 1.5px 0 rgba(255,255,255,0.95)`,
          opacity: E.out(prog(t, ACT.out + 0.18, ACT.out + 0.5)) * (1 - E.in(prog(t, FREE.zero + 0.1, FREE.out))),
          transform: `scaleX(${0.86 + 0.14 * E.out(prog(t, ACT.out + 0.18, ACT.out + 0.6))})`,
        }}
      />
      {ROWS.map((r, i) => {
        const d = i - f;
        const ad = Math.abs(d);
        if (ad > 3.2) return null;
        const clackRow = i === ROWS.length - 1;
        const size = 88 - 32 * Math.min(ad, 1) - 12 * clamp(ad - 1);
        const fade = clackRow ? 1 : 1 - settle;
        const a = clamp(1 - 0.58 * Math.min(ad, 1) - 0.28 * clamp(ad - 1) - 0.14 * clamp(ad - 2)) * fade;
        const b = 0.6 * ad * ad + (clackRow ? 0 : settle * 10);
        const y = WHEEL.y + d * WHEEL.row;
        const rx = -d * 16;
        const exitName = clackRow ? E.in(prog(t, FREE.out - 0.02, FREE.out + 0.26)) : 0;
        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              left: WHEEL.x,
              top: y,
              width: 0,
              height: 0,
              transform: `perspective(1400px) rotateX(${rx}deg)`,
              opacity: a,
              filter: [wheelBlur > 0.4 ? 'url(#wheelBlur)' : '', b > 0.08 ? `blur(${b.toFixed(2)}px)` : ''].join(' ').trim() || undefined,
            }}
          >
            <div
              style={{
                position: 'absolute',
                right: WHEEL.gap,
                top: 0,
                transform: `translate(${-exitName * 160}px, -52%)`,
                fontFamily: SERIF,
                fontSize: size,
                whiteSpace: 'nowrap',
                color: css(th.ink),
                letterSpacing: '-0.01em',
                opacity: 1 - exitName,
                filter: exitName > 0.02 ? `blur(${exitName * 18}px)` : undefined,
              }}
            >
              {r.name}
            </div>
            <div
              style={{
                position: 'absolute',
                left: WHEEL.gap,
                top: 0,
                transform: 'translateY(-52%)',
                fontFamily: SERIF,
                fontSize: size,
                whiteSpace: 'nowrap',
                color: css(th.ink),
                letterSpacing: '-0.005em',
                fontVariantNumeric: 'tabular-nums lining-nums',
              }}
            >
              {clackRow ? (
                <Price t={t} th={th} size={size} />
              ) : (
                <span>{r.price}</span>
              )}
            </div>
          </div>
        );
      })}
    </>
  );
};
