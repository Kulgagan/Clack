// Small, deterministic animation helpers (frame numbers in, numbers out).
export const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const ramp = (f: number, a: number, b: number) => clamp((f - a) / (b - a));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const out2 = (t: number) => 1 - (1 - t) ** 2;
export const out3 = (t: number) => 1 - (1 - t) ** 3;
export const out5 = (t: number) => 1 - (1 - t) ** 5;
export const in2 = (t: number) => t * t;
export const in3 = (t: number) => t * t * t;
export const io3 = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
export const outExpo = (t: number) => (t >= 1 ? 1 : 1 - 2 ** (-10 * t));
export const inExpo = (t: number) => (t <= 0 ? 0 : 2 ** (10 * t - 10));
// overshoot-and-settle, 0 -> 1 (a damped spring sampled in closed form)
export const settle = (t: number, k = 9, z = 0.42) =>
  t <= 0 ? 0 : t >= 1.6 ? 1 : 1 - Math.exp(-z * k * t) * Math.cos(k * Math.sqrt(1 - z * z) * t);

// smooth value noise in [-1, 1]
const hash = (n: number) => {
  const s = Math.sin(n * 127.1 + 311.7) * 43758.5453;
  return (s - Math.floor(s)) * 2 - 1;
};
export const noise = (x: number, seed = 0) => {
  const i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f);
  return lerp(hash(i + seed * 57.0), hash(i + 1 + seed * 57.0), u);
};
// the musical grid of the film: 133 1/3 BPM, bar 0 at film time 4.8 s; Open starts at film 5.0 s
export const BEAT = 0.45 * 24;           // 10.8 frames
