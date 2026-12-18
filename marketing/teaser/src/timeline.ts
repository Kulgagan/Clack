// timeline.ts: every time in the film, in seconds, in one place. Scenes read their times from here,
// and scripts/cues.ts turns the same numbers into the sound cue sheet, so picture and sound can't drift.
import {E, lerp, Pt, seg, springAt, track} from './lib/ease';

export const FILM = 14.0;
export const W = 1920;
export const H = 1080;
export const C: Pt = {x: W / 2, y: H / 2};

// ---- 1. Hook: "Stuck?" (sky) ------------------------------------------------------------------
export const HOOK = {
  textIn: -0.14,
  shake: 0.98, // the word shakes like a refused password
  rise: -0.12, // the buddy rises from below (already moving on frame one)
  halo: 0.84, // halo drops on
  lookL: 1.1,
  lookR: 1.36,
  lookBack: 1.62,
  busy: 1.7, // spinner + dots: it's on it
  out: 2.0, // whip-pan right into the montage
};

// ---- 2. Act: "Just ask." and a carousel of four things it does (iris) ---------------------------
export const ACT = {
  pan: [2.0, 2.92, 3.62, 4.32] as const, // whip-pan starts, one per card
  panDur: 0.4,
  caption: 2.3,
  captionOut: 5.0,
  // card A: a toggle
  aClick: 2.52,
  // card B: a search field, typed into
  bClick: 3.3,
  bType: 3.36,
  bText: 'Tokyo, Friday',
  bRate: 0.021, // s per character
  // card C: a photo dragged into a folder
  cGrab: 3.98,
  cDrop: 4.24,
  // card D: a chart; it circles the answer
  dCircle: 4.66,
  dCircleDur: 0.3,
  dDone: 5.0,
  out: 5.12, // whip up into the price wheel
};
export const CARD_X = (i: number) => 2560 + 1560 * i; // world x of card i's centre
export const CARD_Y = 640;

// ---- 3. Free: the price wheel lands on $0 (rose) -------------------------------------------------
export const FREE = {
  steps: [5.72, 6.06, 6.4, 6.78] as const, // the wheel steps to rows 1, 2, 3, 4
  stepDur: 0.24,
  lastDur: 0.5,
  rollStart: 6.9,
  zero: 7.62, // "$0" lands
  out: 8.02,
};
export const FREE_Y = 1400; // world y of the wheel's centre row (camera whips down to it)
export const ROWS = [
  {name: 'Chat assistant', price: '$20/mo'},
  {name: 'Voice dictation', price: '$15/mo'},
  {name: 'Screen tutor', price: '$25/mo'},
  {name: 'Computer agent', price: '$200/mo'},
  {name: 'Clack', price: '$0'},
];
// the price on Clack's row as it rolls down (each value a flip, decelerating)
export const ROLL = [200, 150, 100, 60, 40, 25, 15, 9, 5, 3, 2, 1, 0];
export const rollTimes = () => {
  const out: number[] = [];
  let t = FREE.rollStart;
  for (let i = 0; i < ROLL.length; i++) {
    out.push(t);
    t += lerp(0.032, 0.12, Math.pow(i / (ROLL.length - 1), 1.6));
  }
  return out;
};

// ---- 4. Local: Wi-Fi drops out, it keeps working, pull back to reveal the Mac (amber) ------------
export const LOCAL = {
  in: 8.02,
  wifi: 8.3,
  drop: [8.5, 8.6, 8.7] as const, // the arcs go, outer first
  cloudGone: 8.62,
  chip: 8.74, // "Offline" status pill
  busy: 8.84,
  done: 9.2, // still works: sparks
  pull: 9.3, // pull back into the laptop
  pullDur: 0.5,
};

// ---- 5. Private: things try to leave, a lock closes (mint) ----------------------------------------
export const PRIV = {
  wash: 9.62,
  rise: 9.84, // chips float up out of the screen
  catch: 10.16, // pulled back in
  lock: 10.4, // the lock rises
  click: 10.66, // shackle snaps shut
  out: 11.3,
};

// ---- 6. End: the wordmark, typed in clacks ---------------------------------------------------------
export const END = {
  launch: 11.3, // the lock opens, the buddy launches
  land: 11.7, // lands as the logo's arrow
  halo: 11.76,
  letters: [11.86, 11.935, 12.01, 12.085, 12.16] as const, // C l a c k
  tagline: 12.42,
  glint: 12.98,
};

// ---- camera for the first three scenes (one continuous world) -----------------------------------
export const camAt = (t: number): Pt => {
  const x = track(t, [
    {t: 0, v: 0},
    {t: ACT.pan[0], v: 0},
    {t: ACT.pan[0] + ACT.panDur, v: CARD_X(0) - C.x + 960 - 960, ease: E.whip},
    {t: ACT.pan[1], v: CARD_X(0) - C.x},
    {t: ACT.pan[1] + ACT.panDur * 0.8, v: CARD_X(1) - C.x, ease: E.whip},
    {t: ACT.pan[2], v: CARD_X(1) - C.x},
    {t: ACT.pan[2] + ACT.panDur * 0.8, v: CARD_X(2) - C.x, ease: E.whip},
    {t: ACT.pan[3], v: CARD_X(2) - C.x},
    {t: ACT.pan[3] + ACT.panDur * 0.8, v: CARD_X(3) - C.x, ease: E.whip},
  ]);
  const y = track(t, [
    {t: 0, v: 0},
    {t: ACT.out, v: 0},
    {t: ACT.out + 0.42, v: FREE_Y - C.y, ease: E.whip},
  ]);
  // in the wheel the world is laid out around the card D column; keep x fixed there
  return {x, y};
};

/** A soft drift so the hold is never dead still (a few px, slow). */
export const drift = (t: number, amp = 6) => ({
  x: Math.sin(t * 0.9) * amp,
  y: Math.cos(t * 0.7) * amp * 0.6,
});

export const springIn = (t: number, t0: number, response = 0.4, damping = 0.7) => springAt(t, t0, response, damping);
export const fadeIn = (t: number, t0: number, d = 0.25) => seg(t, t0, t0 + d, E.out);
export const fadeOut = (t: number, t0: number, d = 0.25) => 1 - seg(t, t0, t0 + d, E.in);
