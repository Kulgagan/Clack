// ease.ts: time-based motion maths. Everything in the film is a function of t in seconds, so the
// same code renders at 60 fps for preview and at 240 fps for the motion-blurred master.
//
// The curves, and why (see README "Motion"):
//  - out   (0.16, 1, 0.3, 1)   entrances: fast start, long soft landing. Things that appear should
//                              respond at once and settle gently (decelerate = "arriving").
//  - in    (0.7, 0, 0.84, 0)   exits: leave slowly then get out of the way ("departing").
//  - whip  (0.87, 0, 0.13, 1)  camera moves and scene changes: an exponential S-curve. Almost all of
//                              the travel happens in the middle third, where motion blur hides it,
//                              and both ends are long and still, so the eye lands softly.
//  - move  (0.65, 0, 0.35, 1)  on-screen moves of objects that stay on screen (cubic S).
//  - emph  (0.2, 0, 0, 1)      Material's "emphasized" curve: big, confident moves.
//  - spring                    the character: a damped oscillator, 4-10 % overshoot reads as alive.

export const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
/** 0..1 progress of t through [t0, t1]. */
export const prog = (t: number, t0: number, t1: number) => clamp((t - t0) / (t1 - t0));
/** Remap with an easing. */
export const seg = (t: number, t0: number, t1: number, ease: (x: number) => number = (x) => x) =>
  ease(prog(t, t0, t1));

/** A CSS-style cubic-bezier easing, solved by Newton then bisection (same as browsers). */
export const bezier = (x1: number, y1: number, x2: number, y2: number) => {
  const cx = 3 * x1;
  const bx = 3 * (x2 - x1) - cx;
  const ax = 1 - cx - bx;
  const cy = 3 * y1;
  const by = 3 * (y2 - y1) - cy;
  const ay = 1 - cy - by;
  const sx = (t: number) => ((ax * t + bx) * t + cx) * t;
  const sy = (t: number) => ((ay * t + by) * t + cy) * t;
  const dx = (t: number) => (3 * ax * t + 2 * bx) * t + cx;
  return (x: number) => {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    let t = x;
    for (let i = 0; i < 8; i++) {
      const e = sx(t) - x;
      if (Math.abs(e) < 1e-6) return sy(t);
      const d = dx(t);
      if (Math.abs(d) < 1e-6) break;
      t -= e / d;
    }
    let lo = 0;
    let hi = 1;
    t = x;
    for (let i = 0; i < 40; i++) {
      const v = sx(t);
      if (Math.abs(v - x) < 1e-7) break;
      if (v < x) lo = t;
      else hi = t;
      t = (lo + hi) / 2;
    }
    return sy(t);
  };
};

export const E = {
  linear: (x: number) => x,
  out: bezier(0.16, 1, 0.3, 1),
  outSoft: bezier(0.22, 1, 0.36, 1),
  in: bezier(0.7, 0, 0.84, 0),
  inSoft: bezier(0.55, 0, 1, 0.45),
  whip: bezier(0.87, 0, 0.13, 1),
  move: bezier(0.65, 0, 0.35, 1),
  emph: bezier(0.2, 0, 0, 1),
  snap: bezier(0.7, 0, 0.2, 1),
  sine: (x: number) => 0.5 - 0.5 * Math.cos(Math.PI * clamp(x)),
};

/**
 * A damped spring from 0 to 1, t seconds after it starts. `response` is the period of the undamped
 * oscillation (Apple's SwiftUI parameterisation), `damping` the damping ratio (1 = no overshoot).
 */
export const spring = (t: number, response = 0.42, damping = 0.72) => {
  if (t <= 0) return 0;
  const w0 = (2 * Math.PI) / response;
  if (damping >= 1) {
    return 1 - Math.exp(-w0 * t) * (1 + w0 * t);
  }
  const wd = w0 * Math.sqrt(1 - damping * damping);
  return 1 - Math.exp(-damping * w0 * t) * (Math.cos(wd * t) + ((damping * w0) / wd) * Math.sin(wd * t));
};

/** Spring that starts at `t0`. */
export const springAt = (t: number, t0: number, response?: number, damping?: number) =>
  spring(t - t0, response, damping);

export type Key<V> = {t: number; v: V; ease?: (x: number) => number};

/** Keyframed number track. Each key's `ease` shapes the segment that ends on it. */
export const track = (t: number, keys: Key<number>[]) => {
  if (t <= keys[0].t) return keys[0].v;
  for (let i = 1; i < keys.length; i++) {
    const k = keys[i];
    if (t <= k.t) {
      const a = keys[i - 1];
      const p = (k.ease ?? E.move)((t - a.t) / (k.t - a.t || 1));
      return a.v + (k.v - a.v) * p;
    }
  }
  return keys[keys.length - 1].v;
};

export type Pt = {x: number; y: number};

/** Quadratic bezier point. */
export const qbez = (a: Pt, c: Pt, b: Pt, k: number): Pt => {
  const m = 1 - k;
  return {x: m * m * a.x + 2 * m * k * c.x + k * k * b.x, y: m * m * a.y + 2 * m * k * c.y + k * k * b.y};
};

/**
 * A curved flight from a to b (like the buddy's own Bezier flights in BuddyPanel.swift): the path
 * bows to one side by `bend` x distance, and `k` is the eased progress along it.
 */
export const arc = (a: Pt, b: Pt, k: number, bend = 0.22): Pt => {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const d = Math.hypot(dx, dy) || 1;
  const off = Math.min(220, d * Math.abs(bend)) * Math.sign(bend || 1);
  const c = {x: a.x + dx / 2 + (-dy / d) * off, y: a.y + dy / 2 + (dx / d) * off};
  return qbez(a, c, b, k);
};

/** Deterministic pseudo-random numbers (mulberry32). */
export const rng = (seed: number) => {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let r = Math.imul(s ^ (s >>> 15), 1 | s);
    r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r;
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
  };
};

/** ReleaseWiggle.angle (shell/Clack/Core/ReleaseWiggle.swift), in degrees. */
export const wiggle = (s: number) => {
  if (s <= 0 || s >= 0.55) return 0;
  const taper = 1 - Math.pow(s / 0.55, 4);
  return 16 * Math.exp(-s / 0.17) * Math.sin(2 * Math.PI * 5.5 * s) * taper;
};
