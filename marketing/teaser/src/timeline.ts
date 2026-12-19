// timeline.ts: every time in the film, in seconds, in one place. Scenes read their times from here,
// and scripts/cues.ts turns the same numbers into the sound cue sheet, so picture and sound can't drift.
import {E, lerp, Pt, seg, springAt, track} from './lib/ease';

export const FILM = 15.6;
export const W = 1920;
export const H = 1080;
export const C: Pt = {x: W / 2, y: H / 2};

// ---- 1. Hook: "Stuck?" (sky) ------------------------------------------------------------------
export const HOOK = {
  textIn: -0.14,
  shake: 1.0, // the word shakes like a refused password
  rise: -0.12, // the buddy rises from below (already moving on frame one)
  halo: 0.88, // halo drops on
  lookL: 1.18,
  lookR: 1.42,
  lookBack: 1.66,
  busy: 1.74, // spinner + dots: it's on it
  out: 2.1, // whip-pan right into the montage
};

// ---- 2. Act: "Just ask." and a carousel of four things it does (iris) ---------------------------
export const ACT = {
  pan: [2.1, 2.88, 3.62, 4.36] as const, // whip-pan starts, one per card
  panDur: 0.46,
  caption: 2.42,
  captionOut: 5.0,
  // card A: a toggle
  aClick: 2.66,
  // card B: a search field, typed into
  bClick: 3.34,
  bType: 3.4,
  bText: 'Tokyo, Friday',
  bRate: 0.026, // s per character
  // card C: a photo dragged into a folder
  cGrab: 4.06,
  cDrop: 4.34,
  // card D: a chart; it circles the answer
  dCircle: 4.8,
  dCircleDur: 0.32,
  dDone: 5.14,
  out: 5.26, // whip down into the price wheel
};
export const CARD_X = (i: number) => 2560 + 1560 * i; // world x of card i's centre
export const CARD_Y = 640;

// ---- 3. Free: the price wheel steps, spins up, and lands on Clack's $0 (rose) ------------------------
export const FREE = {
  step1: 5.84, // two slow, readable steps
  step2: 6.12,
  spin: 6.34, // then it speeds up through the rest of the list
  land: 6.96, // the spin's curve ends (it reaches Clack at 6.79, overshoots and settles)
  zero: 6.79, // Clack reaches the centre: $0 pops
  out: 7.46,
};
export const FREE_Y = 1400; // world y of the wheel's centre row (camera whips down to it)
export const ROWS = [
  {name: 'Chat assistant', price: '$20/mo'},
  {name: 'Voice dictation', price: '$15/mo'},
  {name: 'Screen tutor', price: '$25/mo'},
  {name: 'Meeting notes', price: '$18/mo'},
  {name: 'Writing helper', price: '$12/mo'},
  {name: 'AI search', price: '$20/mo'},
  {name: 'Code assistant', price: '$19/mo'},
  {name: 'Research agent', price: '$200/mo'},
  {name: 'Image tools', price: '$10/mo'},
  {name: 'Email assistant', price: '$15/mo'},
  {name: 'Study helper', price: '$8/mo'},
  {name: 'Computer agent', price: '$200/mo'},
  {name: 'Clack', price: '$0'},
];

// ---- 4. Offline: it switches the Wi-Fi off, you ask, it still answers (amber) --------------------
export const OFF = {
  dive: 7.46, // the camera flies through the 0
  card: 7.66, // the Wi-Fi card comes up
  ask: 7.8, // "No Wi-Fi?"
  click: 8.18, // the buddy flips Wi-Fi off
  drop: [8.25, 8.34, 8.43] as const, // the arcs fall, outer first
  slash: 8.5,
  askOut: 8.8,
  prompt: 8.72, // your question
  busy: 8.92, // it thinks, on device
  reply: 9.16, // its answer writes itself
  still: 9.22, // "Still works."
  done: 9.58, // check
  out: 9.98,
};

// ---- 5. Local: pull back to the Mac; the cloud is cut loose (mint) ---------------------------------
export const LOCAL = {
  pull: 9.98, // pull back into the laptop
  pullDur: 0.55,
  caption: 10.32, // "Runs on your Mac."
  cloud: 10.5, // a cloud, tethered to the laptop
  snip: 10.9, // the tether is cut
  gone: 11.32,
  captionOut: 11.42,
};

// ---- 6. Private: things try to leave, a shield, a lock (lime) ------------------------------------------
export const PRIV = {
  wash: 11.5,
  caption: 11.66, // "Nothing leaves your Mac."
  rise: 11.7, // your things lift off the screen toward a watching cloud
  watcher: 11.72,
  dome: 11.94, // a shield springs up over the Mac
  bounce: 12.08, // they hit it
  catch: 12.2, // and are pulled back in
  lock: 12.46, // the lock rises
  click: 12.72, // shackle snaps shut
  out: 13.2,
};

// ---- 7. End: the wordmark, typed in clacks; then local, private, offline ------------------------------
export const END = {
  launch: 13.2, // the lock opens, the buddy launches
  land: 13.62, // lands as the logo's arrow
  halo: 13.68,
  letters: [13.78, 13.86, 13.94, 14.02, 14.1] as const, // C l a c k
  tagline: 14.28,
  glint: 14.38,
  triad: [14.62, 14.78, 14.94] as const, // Local. Private. Offline.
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
