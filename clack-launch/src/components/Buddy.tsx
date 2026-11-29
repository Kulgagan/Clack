// Buddy.tsx: Clack's buddy cursor, rebuilt from shell/Clack/Overlay/BuddyCursorView.swift.
// The arrow (0,0 18,7 9,9 7,18 pt) in Ember with a white 1.5 pt rim; listening and speaking glow
// along its outline over a soft aura (speaking adds two pulses of light every 2.7 s); thinking shows
// three shimmering dots and the outline as a spinner; letting go of the keys swings it about its tip
// (ReleaseWiggle: 16 deg, 5.5 Hz, 0.55 s) with a 1.16x pop and a small burst of sparks.
// All sizes are in points times `k`. The tip is at (x, y).
import React from 'react';
import {Easing, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {EMBER, SANS} from '../brand';

const ARROW = 'M0 0 L18 7 L9 9 L7 18 Z';
const PERIMETER = 57.06;
const HEAD = PERIMETER * 0.16;
const TAIL = PERIMETER * 0.42;
const LAP = 1.1; // s per trip round the outline
const GLOW_C = {x: 8.5, y: 8.5};
const CORE = '255,161,140'; // Ember 43% of the way to white
const WAVE = '255,126,98'; // Ember 22% of the way to white
const WAVE_PERIOD = 2.7;

const FALLOFF: [number, number][] = [
  [0, 1], [0.12, 0.92], [0.25, 0.71], [0.38, 0.45], [0.5, 0.25], [0.62, 0.12], [0.75, 0.044], [0.88, 0.013], [1, 0],
];
const WAVEFRONT: [number, number][] = [
  [0, 0.1], [0.15, 0.22], [0.3, 0.5], [0.42, 0.82], [0.52, 1], [0.62, 0.82], [0.74, 0.45], [0.86, 0.15], [1, 0],
];
const radial = (rgb: string, profile: [number, number][]) =>
  `radial-gradient(circle closest-side, ${profile.map(([r, a]) => `rgba(${rgb},${a}) ${r * 100}%`).join(', ')})`;

/** ReleaseWiggle.angle, in degrees. */
const wiggleAngle = (t: number) => {
  if (t <= 0 || t >= 0.55) return 0;
  const taper = 1 - Math.pow(t / 0.55, 4);
  return 16 * Math.exp(-t / 0.17) * Math.sin(2 * Math.PI * 5.5 * t) * taper;
};

// a fixed, seeded burst so every render is identical
const rand = (() => {
  let s = 0x9e3779b9;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
})();
const SPARKS = Array.from({length: 20}, (_, i) => {
  const star = i >= 15;
  const a = rand() * Math.PI * 2;
  const dir = rand() * Math.PI * 2;
  return {
    star,
    birth: rand() * 0.07,
    x0: GLOW_C.x + Math.cos(a) * 6,
    y0: GLOW_C.y + Math.sin(a) * 6,
    vx: Math.cos(dir) * ((star ? 70 : 95) + (rand() * 2 - 1) * (star ? 25 : 35)),
    vy: Math.sin(dir) * ((star ? 70 : 95) + (rand() * 2 - 1) * (star ? 25 : 35)),
    g: star ? 80 : 120,
    life: (star ? 0.6 : 0.5) + (rand() * 2 - 1) * 0.15,
    scale: (star ? 0.6 : 0.55) + (rand() * 2 - 1) * (star ? 0.15 : 0.2),
    spin: 4 + (rand() * 2 - 1) * 4,
  };
});

export const Buddy: React.FC<{
  readonly x: number;
  readonly y: number;
  readonly k: number;
  readonly glow: number; // 0..1: listening or speaking light
  readonly speaking: number; // 0..1: speaking's breathing and pulses
  readonly voice: number; // 0..1: listening level
  readonly thinking: number; // 0..1: dots and outline spinner
  readonly celebrateAt?: number; // frame the keys were let go
  readonly label?: string;
  readonly labelOpacity?: number;
}> = ({x, y, k, glow, speaking, voice, thinking, celebrateAt, label, labelOpacity = 0}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame / fps;

  // release: swing about the tip and a 1.16x pop
  const since = celebrateAt === undefined ? -1 : (frame - celebrateAt) / fps;
  const angle = wiggleAngle(since);
  const pop =
    celebrateAt === undefined || frame < celebrateAt
      ? 1
      : 1.16 - 0.16 * spring({frame: frame - celebrateAt, fps, config: {mass: 0.6, stiffness: 420, damping: 11}});

  // light: listening follows the voice; speaking breathes (2.8 s) and radiates (2.7 s)
  const breathe = 0.5 - 0.5 * Math.cos((2 * Math.PI * t) / 2.8);
  const listenAura = {opacity: 0.7 + 0.3 * voice, scale: 0.8 + 0.5 * voice};
  const speakAura = {opacity: 0.8 + 0.2 * breathe, scale: 0.92 + 0.16 * breathe};
  const auraOpacity = listenAura.opacity * (1 - speaking) + speakAura.opacity * speaking;
  const auraScale = listenAura.scale * (1 - speaking) + speakAura.scale * speaking;
  const bloomR = (10 + 9 * voice) * (1 - speaking) + (11 + 6 * breathe) * speaking;
  const bloomA = (0.75 + 0.25 * voice) * (1 - speaking) + speaking;
  const bodyGlowR = (5 + 4 * voice) * (1 - speaking) + (5 + 3 * breathe) * speaking;

  const waves = [0, WAVE_PERIOD / 2].map((offset) => {
    const p = (((t - offset) % WAVE_PERIOD) + WAVE_PERIOD) % WAVE_PERIOD / WAVE_PERIOD;
    return {
      scale: 0.2 + 0.8 * Easing.bezier(0.2, 0.8, 0.2, 1)(p),
      opacity: interpolate(p, [0, 0.1, 0.5, 1], [0, 1, 0.3, 0]) * speaking,
    };
  });

  const trace = ((t / LAP) % 1) * PERIMETER;
  const P = (v: number) => v * k;

  return (
    <div style={{position: 'absolute', left: x, top: y, width: 0, height: 0}}>
      {/* sparks, behind the arrow */}
      {celebrateAt !== undefined && since > 0 && since < 0.9
        ? SPARKS.map((s, i) => {
            const a = since - s.birth;
            if (a < 0 || a > s.life) return null;
            const px = s.x0 + s.vx * a;
            const py = s.y0 + s.vy * a + 0.5 * s.g * a * a;
            const size = 24 * Math.max(0, s.scale - (s.star ? 0.7 : 0.9) * a);
            const alpha = Math.max(0, 1 - (s.star ? 1.4 : 1.7) * a);
            return s.star ? (
              <svg
                key={i}
                viewBox="-12 -12 24 24"
                width={P(size)}
                height={P(size)}
                style={{position: 'absolute', left: P(px - size / 2), top: P(py - size / 2), opacity: alpha, rotate: `${s.spin * a}rad`}}
              >
                <path
                  d="M0 -11 Q2.6 -2.6 11 0 Q2.6 2.6 0 11 Q-2.6 2.6 -11 0 Q-2.6 -2.6 0 -11 Z"
                  fill={`rgb(${CORE})`}
                />
              </svg>
            ) : (
              <div
                key={i}
                style={{
                  position: 'absolute',
                  left: P(px - size / 2),
                  top: P(py - size / 2),
                  width: P(size),
                  height: P(size),
                  borderRadius: '50%',
                  opacity: alpha,
                  background: `radial-gradient(circle closest-side, ${EMBER} 0%, rgba(255,90,54,0.9) 45%, rgba(255,90,54,0) 100%)`,
                }}
              />
            );
          })
        : null}

      {/* everything that swings with the arrow, anchored at the tip */}
      <div style={{position: 'absolute', left: 0, top: 0, width: 0, height: 0, rotate: `${angle}deg`, scale: String(pop)}}>
        <div style={{opacity: glow}}>
          {waves.map((w, i) => (
            <div
              key={i}
              style={{
                position: 'absolute',
                left: P(GLOW_C.x - 48),
                top: P(GLOW_C.y - 48),
                width: P(96),
                height: P(96),
                borderRadius: '50%',
                background: radial(WAVE, WAVEFRONT),
                opacity: w.opacity * 0.42,
                scale: String(w.scale),
              }}
            />
          ))}
          <div
            style={{
              position: 'absolute',
              left: P(GLOW_C.x - 28),
              top: P(GLOW_C.y - 28),
              width: P(56),
              height: P(56),
              borderRadius: '50%',
              background: radial(CORE, FALLOFF),
              opacity: auraOpacity,
              scale: String(auraScale),
            }}
          />
          <svg
            viewBox="-30 -30 80 80"
            width={P(80)}
            height={P(80)}
            style={{position: 'absolute', left: P(-30), top: P(-30), overflow: 'visible', opacity: bloomA, filter: `blur(${P(bloomR) * 0.45}px)`}}
          >
            <path d={ARROW} fill={EMBER} />
          </svg>
        </div>

        <svg
          viewBox="-4 -4 28 28"
          width={P(28)}
          height={P(28)}
          style={{
            position: 'absolute',
            left: P(-4),
            top: P(-4),
            overflow: 'visible',
            filter: `drop-shadow(0 ${P(1)}px ${P(2)}px rgba(0,0,0,${0.3 * (1 - glow)})) drop-shadow(0 0 ${P(bodyGlowR) * 0.6}px rgba(255,90,54,${glow}))`,
          }}
        >
          <path d={ARROW} fill={EMBER} stroke="rgba(255,255,255,0.92)" strokeWidth={1.5} strokeLinejoin="round" />
          {/* thinking: the outline as a spinner */}
          <path
            d={ARROW}
            fill="none"
            stroke="rgba(255,255,255,0.45)"
            strokeWidth={1.75}
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeDasharray={`${TAIL} ${PERIMETER - TAIL}`}
            strokeDashoffset={-trace}
            opacity={thinking}
          />
          <path
            d={ARROW}
            fill="none"
            stroke="#fff"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeDasharray={`${HEAD} ${PERIMETER - HEAD}`}
            strokeDashoffset={-trace - (TAIL - HEAD)}
            opacity={thinking}
          />
        </svg>

        {/* thinking: three dots in the arrow's colour, shimmering 0.15 s apart */}
        {[0, 1, 2].map((i) => {
          const ph = ((((t - 0.15 * i) / 0.45) % 2) + 2) % 2;
          const shimmer = 0.2 + 0.8 * (ph < 1 ? ph : 2 - ph);
          return (
            <div
              key={i}
              style={{
                position: 'absolute',
                left: P(22 + 7 * i),
                top: P(20),
                width: P(5),
                height: P(5),
                borderRadius: '50%',
                background: EMBER,
                boxShadow: `0 ${P(0.5)}px ${P(1)}px rgba(0,0,0,0.2)`,
                opacity: thinking * shimmer,
              }}
            />
          );
        })}
      </div>

      {/* the label beside the tip, shown on arrival */}
      {label ? (
        <div
          style={{
            position: 'absolute',
            left: P(22),
            top: P(22),
            height: P(22),
            padding: `0 ${P(9)}px`,
            borderRadius: P(8),
            background: 'rgba(0,0,0,0.78)',
            color: '#fff',
            fontFamily: SANS,
            fontWeight: 600,
            fontSize: P(12),
            lineHeight: `${P(22)}px`,
            whiteSpace: 'nowrap',
            opacity: labelOpacity,
          }}
        >
          {label}
        </div>
      ) : null}
    </div>
  );
};
