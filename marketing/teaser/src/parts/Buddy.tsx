// Buddy.tsx: Clack's buddy cursor as the film's character. Rebuilt from
// shell/Clack/Overlay/BuddyCursorView.swift: the arrow (0,0 18,7 9,9 7,18 pt) with a white 1.5 pt rim,
// a glow along its own outline over a soft aura, the busy look (the outline becomes a spinner: a
// bright head and a soft tail running round the edge, one lap per 1.1 s, and three shimmering dots),
// the release wiggle about the tip with a pop and a burst of sparks. Added for the film: the logo's
// halo above it, a soft volumetric fill, squash and stretch along its motion, and a morph into the
// logo's own arrow for the end card.
import React, {useId} from 'react';
import {clamp, lerp, rng, spring, wiggle} from '../lib/ease';
import {css, INK, mix, RGB, WHITE} from '../lib/color';

// the app's dart, and the logo's arrow (assets/Logo icon@2x.png, measured; tip at 0,0), 7 points each
// so one can turn into the other: the dart's notch opens into the logo's tail.
const DART: [number, number][] = [
  [0, 0], [18, 7], [9, 9], [9, 9], [9, 9], [9, 9], [7, 18],
];
const LOGO_H = 21; // the logo arrow drawn a little taller than the dart, in the same units
const LOGO: [number, number][] = [
  [0, 0], [0.617, 0.65], [0.377, 0.652], [0.488, 0.925], [0.338, 0.997], [0.205, 0.712], [0, 0.887],
].map(([x, y]) => [x * LOGO_H, y * LOGO_H]);

const PERIMETER = 57.06;
const HEAD = PERIMETER * 0.16;
const TAIL = PERIMETER * 0.42;
const LAP = 1.1;
const GLOW_C = {x: 8.5, y: 8.5};
const FALLOFF: [number, number][] = [
  [0, 1], [0.12, 0.92], [0.25, 0.71], [0.38, 0.45], [0.5, 0.25], [0.62, 0.12], [0.75, 0.044], [0.88, 0.013], [1, 0],
];
const WAVEFRONT: [number, number][] = [
  [0, 0.1], [0.15, 0.22], [0.3, 0.5], [0.42, 0.82], [0.52, 1], [0.62, 0.82], [0.74, 0.45], [0.86, 0.15], [1, 0],
];

// the logo's halo over the dart: an ellipse ring tilted like the lockup's (-22.4 deg)
export const HALO = {cx: 1.6, cy: -5.2, rx: 5.7, ry: 1.8, angle: -22.4, stroke: 1.15};

const R = rng(0x5eed);
const SPARKS = Array.from({length: 30}, (_, i) => {
  const star = i >= 21;
  const a = R() * Math.PI * 2;
  const dir = R() * Math.PI * 2;
  const v = (star ? 78 : 104) + (R() * 2 - 1) * (star ? 28 : 40);
  return {
    star,
    birth: R() * 0.07,
    x0: GLOW_C.x + Math.cos(a) * 6,
    y0: GLOW_C.y + Math.sin(a) * 6,
    vx: Math.cos(dir) * v,
    vy: Math.sin(dir) * v - 18,
    g: star ? 80 : 120,
    life: (star ? 0.62 : 0.52) + (R() * 2 - 1) * 0.15,
    scale: (star ? 0.62 : 0.55) + (R() * 2 - 1) * (star ? 0.15 : 0.2),
    spin: 4 + (R() * 2 - 1) * 4,
  };
});

export type BuddyProps = {
  t: number; // film time, s (drives the loops)
  x: number; // the tip on screen, px
  y: number;
  k: number; // px per point
  color: RGB;
  rot?: number; // deg, about the tip
  glow?: number; // 0..1: the light around it
  pulse?: number; // 0..1: speaking breaths and radiating waves
  busy?: number; // 0..1: outline spinner and dots
  dotsAt?: number; // film time the dots start popping in
  celebrateAt?: number; // film time of the release wiggle and sparks
  halo?: number; // 0..1: halo presence
  haloOffset?: {x: number; y: number}; // pt, the halo lagging behind motion
  haloTilt?: number; // deg
  stretch?: {angle: number; amount: number}; // squash and stretch along the direction of travel
  morph?: number; // 0 dart .. 1 logo arrow
  inkiness?: number; // 0 colour .. 1 logo ink
  opacity?: number;
  press?: number; // 0..1 click squash
  mblur?: {angle: number; px: number}; // directional blur along travel (screen px), between sub-frames
};

const pathOf = (pts: [number, number][]) => `M${pts.map(([x, y]) => `${x.toFixed(3)} ${y.toFixed(3)}`).join(' L')} Z`;

const radialStops = (c: RGB, peak: number, profile: [number, number][]) =>
  profile.map(([r, a], i) => <stop key={i} offset={r} stopColor={css(c)} stopOpacity={a * peak} />);

export const Buddy: React.FC<BuddyProps> = ({
  t,
  x,
  y,
  k,
  color,
  rot = 0,
  glow = 0,
  pulse = 0,
  busy = 0,
  dotsAt,
  celebrateAt,
  halo = 0,
  haloOffset = {x: 0, y: 0},
  haloTilt = 0,
  stretch,
  morph = 0,
  inkiness = 0,
  opacity = 1,
  press = 0,
  mblur,
}) => {
  const id = useId().replace(/:/g, '');
  const accent = mix(color, INK, inkiness);
  const core = mix(color, WHITE, 0.43);
  const wave = mix(color, WHITE, 0.22);
  const hi = mix(accent, WHITE, 0.32 * (1 - inkiness));
  const lo = mix(accent, INK, 0.08);

  const pts = DART.map(([dx, dy], i) => [lerp(dx, LOGO[i][0], morph), lerp(dy, LOGO[i][1], morph)] as [number, number]);
  const d = pathOf(pts);

  // release: swing about the tip with a 1.16x pop that springs back
  const since = celebrateAt === undefined ? -1 : t - celebrateAt;
  const swing = wiggle(since);
  const pop = since < 0 ? 1 : 1 + 0.16 * (1 - spring(since, 0.3, 0.55));

  // speaking: the aura breathes and two waves of light swell out
  const breathe = 0.5 - 0.5 * Math.cos((2 * Math.PI * t) / 1.4);
  const auraScale = lerp(1, 0.92 + 0.16 * breathe, pulse);
  const bloomR = lerp(4.2, 4.6 + 1.6 * breathe, pulse);
  const waves = [0, 1.35].map((off) => {
    const p = ((((t - off) % 2.7) + 2.7) % 2.7) / 2.7;
    const grow = 0.2 + 0.8 * (1 - Math.pow(1 - p, 3));
    const a = p < 0.1 ? p / 0.1 : p < 0.5 ? 1 - 0.7 * ((p - 0.1) / 0.4) : 0.3 * (1 - (p - 0.5) / 0.5);
    return {scale: grow, opacity: a * pulse};
  });

  // busy: the spinner runs clockwise round the outline
  const lap = ((t / LAP) % 1) * PERIMETER;
  const dots = [0, 1, 2].map((i) => {
    const s = dotsAt === undefined ? 0 : spring(t - dotsAt - i * 0.085, 0.32, 0.6);
    const shimmer = 0.6 - 0.4 * Math.cos((2 * Math.PI * (t - i * 0.15)) / 0.9);
    return {s: s * busy, a: shimmer};
  });

  const st = stretch && stretch.amount > 0.001 ? stretch : undefined;
  const stretchT = st
    ? `rotate(${st.angle}) scale(${1 + st.amount}, ${1 / (1 + st.amount * 0.6)}) rotate(${-st.angle})`
    : '';
  const pressT = press > 0 ? `scale(${1 - 0.1 * press})` : '';

  const mb = mblur !== undefined && mblur.px > 0.6;
  const haloA = clamp(halo);
  const haloS = 0.4 + 0.6 * haloA;
  const bob = Math.sin((2 * Math.PI * t) / 1.9) * 0.35;

  return (
    <svg
      width={1}
      height={1}
      style={{position: 'absolute', left: x, top: y, overflow: 'visible', opacity}}
    >
      <defs>
        <radialGradient id={`aura${id}`}>
          {radialStops(core, 0.8, FALLOFF)}
        </radialGradient>
        <radialGradient id={`wave${id}`}>
          {radialStops(wave, 0.32, WAVEFRONT)}
        </radialGradient>
        <linearGradient id={`fill${id}`} x1={0} y1={0} x2={13} y2={15} gradientUnits="userSpaceOnUse">
          <stop offset={0} stopColor={css(hi)} />
          <stop offset={0.55} stopColor={css(accent)} />
          <stop offset={1} stopColor={css(lo)} />
        </linearGradient>
        <filter id={`bloom${id}`} x="-200%" y="-200%" width="500%" height="500%" filterUnits="objectBoundingBox">
          <feGaussianBlur stdDeviation={bloomR} />
        </filter>
        <filter id={`shadow${id}`} x="-100%" y="-100%" width="300%" height="300%">
          <feDropShadow dx={0} dy={0.9} stdDeviation={1.3} floodColor={css(mix(accent, INK, 0.45))} floodOpacity={0.28 * (1 - glow * 0.6)} />
        </filter>
        <filter id={`mb${id}`} filterUnits="userSpaceOnUse" x={-400} y={-400} width={800} height={800}>
          <feGaussianBlur stdDeviation={`${mblur ? mblur.px / k : 0} 0`} />
        </filter>
        <filter id={`haloGlow${id}`} x="-100%" y="-200%" width="300%" height="500%">
          <feGaussianBlur stdDeviation={1.1} />
        </filter>
        <radialGradient id={`spark${id}`}>
          <stop offset={0} stopColor={css(color)} stopOpacity={1} />
          <stop offset={0.45} stopColor={css(color)} stopOpacity={0.9} />
          <stop offset={1} stopColor={css(color)} stopOpacity={0} />
        </radialGradient>
      </defs>

      <g transform={`scale(${k})`}>
        {/* sparks fly out behind the arrow */}
        {since > 0 && since < 1
          ? SPARKS.map((s, i) => {
              const a = since - s.birth;
              if (a < 0 || a > s.life) return null;
              const spread = Math.min(1.6, Math.max(1, 7 / k));
              const px = GLOW_C.x + (s.x0 - GLOW_C.x + s.vx * a) * spread;
              const py = GLOW_C.y + (s.y0 - GLOW_C.y + s.vy * a + 0.5 * s.g * a * a) * spread;
              const size = 24 * Math.max(0, s.scale - (s.star ? 0.7 : 0.9) * a) * 0.5 * Math.min(1, 5 / k);
              const alpha = Math.max(0, 1 - (s.star ? 1.4 : 1.7) * a);
              return s.star ? (
                <path
                  key={i}
                  d="M0 -11 Q2.6 -2.6 11 0 Q2.6 2.6 0 11 Q-2.6 2.6 -11 0 Q-2.6 -2.6 0 -11 Z"
                  fill={css(wave)}
                  opacity={alpha}
                  transform={`translate(${px} ${py}) rotate(${(s.spin * a * 180) / Math.PI}) scale(${size / 11})`}
                />
              ) : (
                <circle key={i} cx={px} cy={py} r={size} fill={`url(#spark${id})`} opacity={alpha} />
              );
            })
          : null}

        <g transform={mb ? `rotate(${mblur!.angle})` : undefined}>
        <g filter={mb ? `url(#mb${id})` : undefined}>
        <g transform={mb ? `rotate(${-mblur!.angle})` : undefined}>
        <g transform={`rotate(${rot + swing}) scale(${pop}) ${stretchT} ${pressT}`}>
          {/* the light: radiating waves, the aura, and a bloom in the arrow's own shape */}
          {glow > 0.001 ? (
            <g opacity={glow}>
              {waves.map((w, i) =>
                w.opacity > 0.002 ? (
                  <circle
                    key={i}
                    cx={GLOW_C.x}
                    cy={GLOW_C.y}
                    r={48 * w.scale}
                    fill={`url(#wave${id})`}
                    opacity={w.opacity}
                  />
                ) : null,
              )}
              <circle
                cx={GLOW_C.x}
                cy={GLOW_C.y}
                r={28 * auraScale}
                fill={`url(#aura${id})`}
                opacity={0.95}
              />
              <path d={d} fill={css(color)} filter={`url(#bloom${id})`} opacity={0.95} />
            </g>
          ) : null}

          {/* the halo, behind the arrow's tip */}
          {haloA > 0.001 ? (
            <g
              opacity={haloA}
              transform={`translate(${HALO.cx + haloOffset.x} ${HALO.cy + haloOffset.y + bob}) rotate(${HALO.angle + haloTilt}) scale(${haloS})`}
            >
              <ellipse rx={HALO.rx} ry={HALO.ry} fill="none" stroke={css(core)} strokeWidth={HALO.stroke * 2.2} filter={`url(#haloGlow${id})`} opacity={0.55 * (1 - inkiness)} />
              <ellipse rx={HALO.rx} ry={HALO.ry} fill="none" stroke={css(mix(accent, WHITE, 0.08 * (1 - inkiness)))} strokeWidth={HALO.stroke} />
            </g>
          ) : null}

          {/* the arrow */}
          <path
            d={d}
            fill={`url(#fill${id})`}
            stroke={css(WHITE)}
            strokeOpacity={(busy > 0 ? lerp(0.9, 0.35, busy) : 0.9) * (1 - inkiness)}
            strokeWidth={1.5}
            strokeLinejoin="round"
            filter={`url(#shadow${id})`}
          />
          {/* soft specular along the leading edge */}
          <path d={d} fill="none" stroke={css(WHITE)} strokeOpacity={0.35 * (1 - inkiness)} strokeWidth={0.6} strokeLinejoin="round" transform="translate(0.35 0.5)" />

          {/* busy: the spinner and the dots */}
          {busy > 0.001 ? (
            <g opacity={busy}>
              <path
                d={d}
                fill="none"
                stroke={css(WHITE)}
                strokeOpacity={0.5}
                strokeWidth={1.75}
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeDasharray={`${TAIL} ${PERIMETER - TAIL}`}
                strokeDashoffset={-lap}
              />
              <path
                d={d}
                fill="none"
                stroke={css(WHITE)}
                strokeWidth={2.1}
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeDasharray={`${HEAD} ${PERIMETER - HEAD}`}
                strokeDashoffset={-(lap + TAIL - HEAD)}
              />
            </g>
          ) : null}
          {dots.map((p, i) =>
            p.s > 0.001 ? (
              <circle key={i} cx={24.5 + 7 * i} cy={22.5} r={2.5 * p.s} fill={css(color)} opacity={p.a} />
            ) : null,
          )}
        </g>
        </g>
        </g>
        </g>
      </g>
    </svg>
  );
};
