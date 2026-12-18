// timeline.ts: every time in the film, in seconds, in one place. Scenes read their times from here,
// and scripts/cues.ts turns the same numbers into the sound cue sheet, so picture and sound can't drift.
import {E, lerp, Pt, seg, springAt, track} from './lib/ease';

export const FILM = 20.0;
export const W = 1920;
export const H = 1080;
export const C: Pt = {x: W / 2, y: H / 2};

// ---- 1. Hook: "Stuck?" (sky) ------------------------------------------------------------------
export const HOOK = {
  textIn: -0.14,
  shake: 1.18, // the word shakes like a refused password
  rise: -0.12, // the buddy rises from below (already moving on frame one)
  halo: 0.98, // halo drops on
  lookL: 1.4,
  lookR: 1.7,
  lookBack: 2.0,
  busy: 2.1, // spinner + dots: it's on it
  out: 2.6, // whip-pan right into the montage
};

// ---- 2. Act: "Just ask." and a carousel of four things it does (iris) ---------------------------
export const ACT = {
  pan: [2.6, 3.6, 4.55, 5.5] as const, // whip-pan starts, one per card
  panDur: 0.5,
  caption: 2.95,
  captionOut: 6.3,
  // card A: a toggle
  aClick: 3.22,
  // card B: a search field, typed into
  bClick: 4.08,
  bType: 4.15,
  bText: 'Tokyo, Friday',
  bRate: 0.03, // s per character
  // card C: a photo dragged into a folder
  cGrab: 5.02,
  cDrop: 5.38,
  // card D: a chart; it circles the answer
  dCircle: 5.98,
  dCircleDur: 0.4,
  dDone: 6.42,
  out: 6.6, // whip down into the price wheel
};
export const CARD_X = (i: number) => 2560 + 1560 * i; // world x of card i's centre
export const CARD_Y = 640;

// ---- 3. Free: the price wheel lands on $0 (rose) -------------------------------------------------
export const ROLL = [200, 150, 100, 60, 40, 25, 15, 9, 5, 3, 2, 1, 0];
const ROLL_START = 8.82;
// each flip of the rolling price, decelerating
export const rollTimes = () => {
  const out: number[] = [];
  let t = ROLL_START;
  for (let i = 0; i < ROLL.length; i++) {
    out.push(t);
    t += lerp(0.036, 0.14, Math.pow(i / (ROLL.length - 1), 1.6));
  }
  return out;
};
export const FREE = {
  steps: [7.35, 7.78, 8.21, 8.66] as const, // the wheel steps to rows 1, 2, 3, 4
  stepDur: 0.3,
  lastDur: 0.6,
  rollStart: ROLL_START,
  zero: rollTimes()[ROLL.length - 1], // "$0" lands
  out: 10.2,
};
export const FREE_Y = 1400; // world y of the wheel's centre row (camera whips down to it)
export const ROWS = [
  {name: 'Chat assistant', price: '$20/mo'},
  {name: 'Voice dictation', price: '$15/mo'},
  {name: 'Screen tutor', price: '$25/mo'},
  {name: 'Computer agent', price: '$200/mo'},
  {name: 'Clack', price: '$0'},
];

// ---- 4. Offline: it switches the Wi-Fi off, you ask, it still answers (amber) --------------------
export const OFF = {
  dive: 10.2, // the camera flies through the 0
  card: 10.45, // the Wi-Fi card comes up
  ask: 10.62, // "No Wi-Fi?"
  click: 11.05, // the buddy flips Wi-Fi off
  drop: [11.12, 11.22, 11.32] as const, // the arcs fall, outer first
  slash: 11.4,
  askOut: 11.72,
  prompt: 11.62, // your question
  busy: 11.85, // it thinks, on device
  reply: 12.15, // its answer writes itself
  still: 12.22, // "Still works."
  done: 12.62, // check
  out: 13.1,
};

// ---- 5. Local: pull back to the Mac; the cloud is cut loose (mint) ---------------------------------
export const LOCAL = {
  pull: 13.1, // pull back into the laptop
  pullDur: 0.6,
  caption: 13.48, // "Runs on your Mac."
  cloud: 13.72, // a cloud, tethered to the laptop
  snip: 14.2, // the tether is cut
  gone: 14.7,
  captionOut: 15.02,
};

// ---- 6. Private: things try to leave, a shield, a lock (lime) ------------------------------------------
export const PRIV = {
  wash: 15.1,
  caption: 15.28, // "Nothing leaves your Mac."
  rise: 15.32, // your things lift off the screen toward a watching cloud
  watcher: 15.36,
  dome: 15.6, // a shield springs up over the Mac
  bounce: 15.76, // they hit it
  catch: 15.9, // and are pulled back in
  lock: 16.22, // the lock rises
  click: 16.52, // shackle snaps shut
  out: 17.2,
};

// ---- 7. End: the wordmark, typed in clacks; then local, private, offline ------------------------------
export const END = {
  launch: 17.2, // the lock opens, the buddy launches
  land: 17.62, // lands as the logo's arrow
  halo: 17.68,
  letters: [17.78, 17.86, 17.94, 18.02, 18.1] as const, // C l a c k
  tagline: 18.3,
  glint: 18.4,
  triad: [18.74, 18.92, 19.1] as const, // Local. Private. Offline.
};

// ---- camera for the first three scenes (one continuous world) -----------------------------------
export const camAt = (t: number): Pt => {
  const x = track(t, [
    {t: 0, v: 0},
    {t: ACT.pan[0], v: 0},
    {t: ACT.pan[0] + ACT.panDur, v: CARD_X(0) - C.x + 960 - 960, ease: E.whip},
    {t: ACT.pan[1], v: CARD_X(0) - C.x},
    {t: ACT.pan[1] + ACT.panDur * 0.84, v: CARD_X(1) - C.x, ease: E.whip},
    {t: ACT.pan[2], v: CARD_X(1) - C.x},
    {t: ACT.pan[2] + ACT.panDur * 0.84, v: CARD_X(2) - C.x, ease: E.whip},
    {t: ACT.pan[3], v: CARD_X(2) - C.x},
    {t: ACT.pan[3] + ACT.panDur * 0.84, v: CARD_X(3) - C.x, ease: E.whip},
  ]);
  const y = track(t, [
    {t: 0, v: 0},
    {t: ACT.out, v: 0},
    {t: ACT.out + 0.5, v: FREE_Y - C.y, ease: E.whip},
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
