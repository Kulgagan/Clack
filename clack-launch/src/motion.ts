// motion.ts: the film's shared motion: cursor glides (springs picked in the Motion Lab) and halo pulses.
import {Easing, interpolate, spring, type SpringConfig} from 'remotion';
import {FPS} from './timeline';

// Two candidate feels for every glide of the halo cursor. Both run over the same number of frames.
export const CURSOR_SPRINGS = {
  // A: an ease-out with no overshoot. Arrives and is simply there.
  glide: {damping: 200, stiffness: 100, mass: 1},
  // B: about 6% overshoot, then settles. A little life, still calm.
  settle: {damping: 12, stiffness: 90, mass: 0.9},
} satisfies Record<string, Partial<SpringConfig>>;

export type CursorSpring = keyof typeof CURSOR_SPRINGS;
export type HaloPulse = 'echo' | 'breath';

// The owner's picks from the Motion Lab (2026-11-28): spring B Settle, pulse 1 Echo.
export const PICK: {spring: CursorSpring; pulse: HaloPulse} = {spring: 'settle', pulse: 'echo'};

type Pt = {x: number; y: number};

/**
 * Where a gliding cursor is: a curved path from `from` to `to`, bent like the buddy's own
 * flights in BuddyPanel.swift (bend = min(140, distance * 0.22)), driven by a spring.
 * Also returns a small tilt into the direction of travel.
 */
export const glide = (
  frame: number,
  start: number,
  frames: number,
  from: Pt,
  to: Pt,
  which: CursorSpring,
  bendSign: 1 | -1 = 1,
) => {
  const at = (f: number) => {
    const k = spring({
      frame: f - start,
      fps: FPS,
      config: CURSOR_SPRINGS[which],
      durationInFrames: frames,
    });
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const dist = Math.hypot(dx, dy) || 1;
    const bend = Math.min(140, dist * 0.22) * bendSign;
    const c = {x: from.x + dx / 2 + (-dy / dist) * bend, y: from.y + dy / 2 + (dx / dist) * bend};
    const a = 1 - k;
    return {
      x: a * a * from.x + 2 * a * k * c.x + k * k * to.x,
      y: a * a * from.y + 2 * a * k * c.y + k * k * to.y,
      k,
    };
  };
  const p = at(frame);
  const q = at(frame - 1);
  const tilt = Math.max(-7, Math.min(7, (p.x - q.x) * 0.12));
  return {x: p.x, y: p.y, k: p.k, tilt};
};

/** Echo pulse: two rings in the halo's shape lift off the halo and dissolve outward. */
export const echoRings = (frame: number, start: number) =>
  [0, 8].map((delay) => {
    const t = frame - start - delay;
    const p = interpolate(t, [0, 30], [0, 1], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
      easing: Easing.bezier(0.22, 1, 0.36, 1),
    });
    return {
      scale: 1.1 + 1.9 * p,
      strokeScale: 0.7 - 0.5 * p,
      opacity: t < 0 || t > 30 ? 0 : interpolate(p, [0, 0.12, 1], [0, 0.6, 0]),
    };
  });

/** Breath pulse: the halo itself lifts and swells, then settles back with a soft spring. */
export const breath = (frame: number, start: number) => {
  const cfg = {damping: 14, stiffness: 170, mass: 0.8};
  const up = spring({frame: frame - start, fps: FPS, config: cfg});
  const down = spring({frame: frame - start - 10, fps: FPS, config: cfg});
  const amount = up - down;
  return {lift: amount, scale: 1 + 0.2 * amount};
};

/** The press of a cursor: a quick squash toward the tip and back. 0 = rest, 1 = fully pressed. */
export const press = (frame: number, at: number) =>
  interpolate(frame - at, [-3, 0, 2, 10], [0, 1, 1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: Easing.bezier(0.33, 0, 0.2, 1),
  });
