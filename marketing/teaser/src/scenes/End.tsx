// End.tsx (11.3-14.0 s, paper): the buddy lands as the logo's own arrow, the halo drops onto it, and
// "Clack" types itself in, one key at a time (C, l, a, c, k: five clacks). Then "Coming soon to macOS".
// The logo is the owner's own artwork (public/logo/lockup-alpha.png, the lockup PNG with its paper
// made transparent), cut into parts; nothing of it is redrawn at rest.
import React from 'react';
import {Img, staticFile} from 'remotion';
import {css, INK, mix, TINT, WHITE} from '../lib/color';
import {clamp, E, lerp, prog, spring} from '../lib/ease';
import {Letters} from '../parts/Letters';
import {SERIF} from '../lib/font';

const TRIAD = ['Local', 'Private', 'Offline'];
import {END} from '../timeline';
import {by} from '../format';

const SRC = 'logo/lockup-alpha.png';
const PNG = {w: 2400, h: 1200};
// lockup ink box (402,354)-(1997,847): placed 860 / 900 px wide, centred on the frame's focus line
export const LS = by(860, 900) / 1595;
export const LOCKUP_C = by({x: 540, y: 790}, {x: 960, y: 410});
export const LO = {x: LOCKUP_C.x - (402 + 797.5) * LS, y: LOCKUP_C.y - (354 + 246.5) * LS};
export const TIP_END = {x: LO.x + 539.5 * LS, y: LO.y + 494 * LS};
export const K_END = (351 * LS) / (0.997 * 21);
// the logo's halo relative to its tip, in buddy units at K_END
export const HALO_END = {cx: ((502.8 - 539.5) * LS) / K_END, cy: ((410.92 - 494) * LS) / K_END};

type Box = {x: number; y: number; w: number; h: number};
const ARROW: Box = {x: 523, y: 484, w: 245, h: 372};
const HALO: Box = {x: 392, y: 344, w: 222, h: 136};
const LETTERS: Box[] = [
  {x: 872, y: 500, w: 313, h: 360},
  {x: 1185, y: 500, w: 146, h: 360},
  {x: 1331, y: 500, w: 219, h: 360},
  {x: 1550, y: 500, w: 201, h: 360},
  {x: 1751, y: 500, w: 255, h: 360},
];

const Crop: React.FC<{b: Box; style?: React.CSSProperties; origin?: string}> = ({b, style, origin}) => (
  <div
    style={{
      position: 'absolute',
      left: LO.x + b.x * LS,
      top: LO.y + b.y * LS,
      width: b.w * LS,
      height: b.h * LS,
      overflow: 'hidden',
      transformOrigin: origin ?? '50% 100%',
      ...style,
    }}
  >
    <Img
      src={staticFile(SRC)}
      style={{position: 'absolute', left: -b.x * LS, top: -b.y * LS, width: PNG.w * LS, height: PNG.h * LS, maxWidth: 'none'}}
    />
  </div>
);

/** When the drawn buddy hands over to the logo's own pixels. */
export const HANDOFF = END.land + 0.2;

export const End: React.FC<{t: number}> = ({t}) => {
  if (t < END.launch) return null;
  const hand = E.out(prog(t, HANDOFF, HANDOFF + 0.14));
  const glow = spring(t - END.land, 0.6, 0.9) * (1 - 0.65 * prog(t, END.land + 0.5, 20));
  return (
    <>
      {/* a last warm light where it lands */}
      <div
        style={{
          position: 'absolute',
          left: TIP_END.x + 60 - 360,
          top: TIP_END.y + 90 - 360,
          width: 720,
          height: 720,
          borderRadius: '50%',
          background: `radial-gradient(circle closest-side, ${css(mix(TINT.ember, WHITE, 0.55), 0.45)}, ${css(mix(TINT.ember, WHITE, 0.55), 0)})`,
          opacity: clamp(glow),
        }}
      />
      {hand > 0 ? (
        <>
          <Crop b={ARROW} style={{opacity: hand}} />
          <Crop b={HALO} style={{opacity: hand}} />
        </>
      ) : null}
      {LETTERS.map((b, i) => {
        const at = END.letters[i];
        const s = spring(t - at, 0.3, 0.58);
        if (t < at) return null;
        const a = clamp((t - at) / 0.05);
        const bl = (1 - clamp(s)) * 10;
        return (
          <Crop
            key={i}
            b={b}
            style={{
              opacity: a,
              transform: `translateY(${(1 - s) * 26}px) scale(${lerp(0.5, 1, s)})`,
              filter: bl > 0.1 ? `blur(${bl}px)` : undefined,
            }}
          />
        );
      })}
      {/* a soft glint across the whole mark, once */}
      {t > END.glint && t < END.glint + 0.9 ? (
        <div
          style={{
            position: 'absolute',
            left: LO.x,
            top: LO.y,
            width: PNG.w * LS,
            height: PNG.h * LS,
            WebkitMaskImage: `url(${staticFile(SRC)})`,
            WebkitMaskSize: '100% 100%',
            maskImage: `url(${staticFile(SRC)})`,
            maskSize: '100% 100%',
            background: (() => {
              const p = lerp(14, 86, E.move(prog(t, END.glint, END.glint + 0.8)));
              return `linear-gradient(112deg, rgba(255,236,224,0) ${p - 9}%, rgba(255,226,210,0.9) ${p}%, rgba(255,236,224,0) ${p + 9}%)`;
            })(),
          }}
        />
      ) : null}
      <Letters
        text="Coming soon to macOS"
        by="word"
        t={t}
        at={END.tagline}
        x={LOCKUP_C.x}
        y={by(1022, 648)}
        size={by(52, 48)}
        color={INK}
        alpha={0.58}
        stagger={0.075}
        dur={0.6}
        blur={14}
        rise={0.5}
        tracking={0}
      />
      {/* the three promises, each landing on a hard tap */}
      <div style={{position: 'absolute', left: LOCKUP_C.x, top: by(1124, 748), transform: 'translate(-50%, -50%)', display: 'flex', gap: by(30, 34), whiteSpace: 'nowrap', fontFamily: SERIF, fontSize: by(70, 60), lineHeight: 1, color: css(INK)}}>
        {TRIAD.map((w, i) => {
          const at = END.triad[i];
          const s = spring(t - at, 0.26, 0.55);
          const a = clamp((t - at) / 0.06);
          return (
            <span
              key={w}
              style={{
                display: 'inline-block',
                opacity: a * 0.9,
                transform: `translateY(${(1 - s) * 22}px) scale(${lerp(1.35, 1, clamp(s))})`,
                filter: s < 0.95 ? `blur(${((1 - clamp(s)) * 10).toFixed(2)}px)` : undefined,
                transformOrigin: '50% 70%',
              }}
            >
              {w}
              <span style={{color: css(TINT.ember)}}>.</span>
            </span>
          );
        })}
      </div>
    </>
  );
};
