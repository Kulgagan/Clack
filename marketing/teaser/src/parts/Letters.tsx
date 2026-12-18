// Letters.tsx: kinetic type. Each letter (or word) comes in from a soft blur, rises a little and
// sharpens, staggered, on an ease-out; it leaves on an ease-in, blurring and drifting the way the
// camera is about to go. Blur-to-sharp reads as "focusing", which is the eye's own way of landing.
import React from 'react';
import {css, RGB} from '../lib/color';
import {E, lerp, prog} from '../lib/ease';
import {SERIF} from '../lib/font';

export type LettersProps = {
  text: string;
  t: number;
  at: number; // first unit starts
  x: number;
  y: number; // centre line of the text
  size: number;
  color: RGB;
  alpha?: number;
  align?: 'center' | 'left' | 'right';
  by?: 'letter' | 'word';
  stagger?: number;
  dur?: number;
  blur?: number; // px at the start
  rise?: number; // px it rises through
  scaleFrom?: number;
  out?: number; // first unit starts leaving
  outDur?: number;
  outStagger?: number;
  outDx?: number;
  outDy?: number;
  outBlur?: number;
  italic?: boolean;
  weight?: number;
  tracking?: number; // em
  shakeX?: number; // px, applied to the whole line
  style?: React.CSSProperties;
  unitStyle?: (i: number, n: number) => React.CSSProperties;
};

export const Letters: React.FC<LettersProps> = ({
  text,
  t,
  at,
  x,
  y,
  size,
  color,
  alpha = 1,
  align = 'center',
  by = 'letter',
  stagger = 0.035,
  dur = 0.55,
  blur = 16,
  rise = 0.32,
  scaleFrom = 1,
  out,
  outDur = 0.3,
  outStagger = 0.02,
  outDx = 0,
  outDy = -40,
  outBlur = 18,
  italic = false,
  weight = 400,
  tracking = -0.01,
  shakeX = 0,
  style,
  unitStyle,
}) => {
  const units = by === 'word' ? text.split(/(\s+)/) : Array.from(text);
  const shown = units.filter((u) => u.trim().length > 0).length;
  let k = -1;
  const tx = align === 'center' ? '-50%' : align === 'right' ? '-100%' : '0%';
  return (
    <div
      style={{
        position: 'absolute',
        left: x + shakeX,
        top: y,
        transform: `translate(${tx}, -50%)`,
        whiteSpace: 'pre',
        fontFamily: SERIF,
        fontSize: size,
        fontWeight: weight,
        fontStyle: italic ? 'italic' : 'normal',
        letterSpacing: `${tracking}em`,
        lineHeight: 1,
        color: css(color),
        fontKerning: 'normal',
        ...style,
      }}
    >
      {units.map((u, i) => {
        if (u.trim().length === 0) return <span key={i}>{u}</span>;
        k += 1;
        const s0 = at + k * stagger;
        const pin = E.out(prog(t, s0, s0 + dur));
        const pout = out === undefined ? 0 : E.in(prog(t, out + k * outStagger, out + k * outStagger + outDur));
        const a = Math.min(1, pin * 1.4) * (1 - pout) * alpha;
        const b = (1 - pin) * blur + pout * outBlur;
        if (a <= 0.002) {
          return (
            <span key={i} style={{display: 'inline-block', opacity: 0}}>
              {u}
            </span>
          );
        }
        return (
          <span
            key={i}
            style={{
              display: 'inline-block',
              opacity: a,
              filter: b > 0.05 ? `blur(${b}px)` : undefined,
              transform: `translate(${pout * outDx}px, ${(1 - pin) * rise * size + pout * outDy}px) scale(${lerp(scaleFrom, 1, pin)})`,
              transformOrigin: '50% 70%',
              ...(unitStyle ? unitStyle(k, shown) : {}),
            }}
          >
            {u}
          </span>
        );
      })}
    </div>
  );
};
