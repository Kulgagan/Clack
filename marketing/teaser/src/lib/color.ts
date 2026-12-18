// color.ts: Clack's buddy tints (brain/clack_brain/home/home.html TINTS) and perceptual mixing.
// The buddy's own colours are deep; every background is a lighter tint of the same hue, mixed in
// OKLab so the hue stays true as it lightens (sRGB mixing drifts blue toward purple, red toward pink).

export type RGB = [number, number, number];

export const hex = (h: string): RGB => {
  const n = parseInt(h.replace('#', ''), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};

const toLin = (c: number) => {
  const v = c / 255;
  return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
};
const fromLin = (v: number) => {
  const c = v <= 0.0031308 ? 12.92 * v : 1.055 * Math.pow(v, 1 / 2.4) - 0.055;
  return Math.round(Math.min(1, Math.max(0, c)) * 255);
};

const toOklab = ([r, g, b]: RGB) => {
  const lr = toLin(r);
  const lg = toLin(g);
  const lb = toLin(b);
  const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
  const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
  const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
};
const fromOklab = ([L, a, b]: number[]): RGB => {
  const l = Math.pow(L + 0.3963377774 * a + 0.2158037573 * b, 3);
  const m = Math.pow(L - 0.1055613458 * a - 0.0638541728 * b, 3);
  const s = Math.pow(L - 0.0894841775 * a - 1.291485548 * b, 3);
  return [
    fromLin(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
    fromLin(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
    fromLin(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s),
  ];
};

/** Mix a toward b by t, in OKLab. */
export const mix = (a: RGB, b: RGB, t: number): RGB => {
  const A = toOklab(a);
  const B = toOklab(b);
  return fromOklab(A.map((v, i) => v + (B[i] - v) * t));
};

export const css = (c: RGB, a = 1) => (a >= 1 ? `rgb(${c[0]},${c[1]},${c[2]})` : `rgba(${c[0]},${c[1]},${c[2]},${a})`);

export const WHITE: RGB = [255, 255, 255];
export const INK: RGB = hex('#16171B');
export const PAPER: RGB = hex('#F4EFE6');

export const TINT = {
  ember: hex('#FF5A36'),
  amber: hex('#FFB020'),
  lime: hex('#8BD13A'),
  mint: hex('#22D3A6'),
  sky: hex('#2EA8FF'),
  iris: hex('#6E6BFF'),
  rose: hex('#FF4F9A'),
} as const;
export type TintName = keyof typeof TINT;

/** A scene's palette, all derived from one buddy tint. */
export type Theme = {
  name: TintName | 'paper';
  accent: RGB; // the buddy's own colour (deep)
  soft: RGB; // lighter accent for glows and UI fills
  top: RGB; // backdrop, top of frame
  mid: RGB;
  bottom: RGB; // backdrop, bottom of frame
  pool: RGB; // the big soft light pooled at the bottom
  ink: RGB; // text colour, ink tinted a touch toward the hue
};

export const theme = (name: TintName): Theme => {
  const accent = TINT[name];
  return {
    name,
    accent,
    soft: mix(accent, WHITE, 0.42),
    top: mix(accent, WHITE, 0.975),
    mid: mix(accent, WHITE, 0.88),
    bottom: mix(accent, WHITE, 0.6),
    pool: mix(accent, WHITE, 0.3),
    ink: mix(INK, accent, 0.1),
  };
};

export const PAPER_THEME: Theme = {
  name: 'paper',
  accent: TINT.ember,
  soft: mix(TINT.ember, WHITE, 0.42),
  top: mix(PAPER, WHITE, 0.55),
  mid: PAPER,
  bottom: mix(PAPER, TINT.ember, 0.1),
  pool: mix(TINT.ember, WHITE, 0.55),
  ink: INK,
};

export const mixTheme = (a: Theme, b: Theme, t: number): Theme => ({
  name: t < 0.5 ? a.name : b.name,
  accent: mix(a.accent, b.accent, t),
  soft: mix(a.soft, b.soft, t),
  top: mix(a.top, b.top, t),
  mid: mix(a.mid, b.mid, t),
  bottom: mix(a.bottom, b.bottom, t),
  pool: mix(a.pool, b.pool, t),
  ink: mix(a.ink, b.ink, t),
});
