// timeline.ts: every time in the film, in seconds, in one place. Scenes read their times from here,
// and scripts/cues.ts turns the same numbers into the sound cue sheet, so picture and sound can't drift.
import {E, lerp, Pt, seg, springAt, track} from './lib/ease';
import {by} from './format';

export const FILM = 16.7;
export const W = by(1080, 1920);
export const H = by(1920, 1080);
export const C: Pt = {x: W / 2, y: H / 2};
/** Where the eye rests: a little above centre in 9:16, clear of Instagram's caption and buttons. */
export const FOCUS_Y = by(860, 540);
/** The last 0.3 s turn back into the first frame, so the Reel loops seamlessly. */
export const LOOP = 0.3;
/** Snap a time to the 60 fps output grid (impact frames must fill whole output frames). */
/** Snap to a 30 fps frame boundary (every other 60 fps frame), so a beat or an impact frame survives
 * Instagram converting a 60 fps upload to 30. */
export const onFrame = (t: number) => Math.round(t * 30) / 30;

// ---- 1. Hook: "Stuck?" (sky) ------------------------------------------------------------------
export const HOOK = {
  textIn: -0.5, // "Stuck?" is already readable on frame one (the Reel's first frame is its hook)
  shake: 1.06, // the word shakes like a refused password
  rise: -0.12, // the buddy rises from below (already moving on frame one)
  halo: onFrame(0.88), // halo drops on: the first impact
  lookL: 1.24,
  lookR: 1.48,
  lookBack: 1.72,
  busy: 1.8, // spinner + dots: it's on it
  out: 2.16, // whip-pan right into the montage
};

// ---- 2. Act: "Just ask Clack." and a carousel of four things it does (iris) ------------------------
export const ACT = {
  pan: [2.16, 2.94, 3.68, 4.42] as const, // whip-pan starts, one per card
  panDur: 0.46,
  caption: 2.48,
  captionOut: 5.06,
  // card A: a toggle
  aClick: 2.72,
  // card B: a search field, typed into
  bClick: 3.4,
  bType: 3.46,
  bText: 'Tokyo, Friday',
  bRate: 0.026, // s per character
  // card C: a photo dragged into a folder
  cGrab: 4.12,
  cDrop: 4.4,
  // card D: a chart; it circles the answer
  dCircle: 4.86,
  dCircleDur: 0.32,
  dDone: 5.2,
  out: 5.32, // whip down into the price wheel
};
export const CARD_X = (i: number) => by(1700 + 1200 * i, 2560 + 1560 * i); // world x of card i's centre
export const CARD_Y = by(1000, 640);

// ---- 3. Free: the price wheel steps, spins up, and lands on Clack's $0 (rose) ------------------------
const SPIN_START = 6.52;
const SPIN_END = 7.38;
export const FREE = {
  step1: 5.92, // two slow, readable steps
  step2: 6.24,
  spin: SPIN_START, // then it speeds up through the rest of the list
  land: SPIN_END, // the spin's curve ends
  zero: onFrame(SPIN_START + 0.727 * (SPIN_END - SPIN_START)), // Clack reaches the centre: $0 (impact)
  out: 7.7,
};
export const FREE_Y = by(2700, 1400); // world y of the wheel's centre row (camera whips down to it)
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
  dive: 7.7, // the camera flies through the 0
  card: 7.9, // the Wi-Fi card comes up
  ask: 8.04, // "No Wi-Fi?"
  click: 8.42, // the buddy flips Wi-Fi off (impact a beat later, as the switch lands)
  drop: [8.49, 8.58, 8.67] as const, // the arcs fall, outer first
  slash: 8.74,
  askOut: 9.04,
  prompt: 8.96, // your question
  busy: 9.16, // it thinks, on device
  reply: 9.4, // its answer writes itself
  still: 9.46, // "Still works."
  done: 9.82, // check
  out: 10.22,
};

// ---- 5. Local: pull back to the Mac; the cloud is cut loose (mint) ---------------------------------
export const LOCAL = {
  pull: 10.22, // pull back into the laptop
  pullDur: 0.55,
  caption: 10.56, // "Runs on your Mac."
  cloud: 10.74, // a cloud, tethered to the laptop
  snip: 11.14, // the tether is cut
  gone: 11.56,
  captionOut: 11.66,
};

// ---- 6. Private: things try to leave, a shield, a lock (lime) ------------------------------------------
export const PRIV = {
  wash: 11.74,
  caption: 11.9, // "Nothing leaves your Mac."
  rise: 11.94, // your things lift off the screen toward a watching cloud
  watcher: 11.96,
  dome: 12.18, // a shield springs up over the Mac
  bounce: 12.32, // they hit it
  catch: 12.44, // and are pulled back in
  lock: 12.7, // the lock rises
  click: onFrame(12.96), // shackle snaps shut: impact
  out: 13.5,
};

// ---- 7. End: the wordmark, typed in clacks; then local, private, offline ------------------------------
export const END = {
  launch: 13.5, // the lock opens, the buddy launches
  land: onFrame(13.92), // lands as the logo's arrow: the biggest impact
  halo: 13.98,
  letters: [14.1, 14.18, 14.26, 14.34, 14.42] as const, // C l a c k
  tagline: 14.62,
  glint: 14.72,
  triad: [14.98, 15.15, onFrame(15.32)] as const, // Local. Private. Offline.
  loop: FILM - LOOP, // and back to the first frame
};

/** The impact frames: when, where they centre (filled in by the film), and how hard (0..1). */
export const IMPACTS = [
  {t: HOOK.halo, size: 0.55, at: 'halo'},
  {t: FREE.zero, size: 1.0, at: 'zero'},
  {t: onFrame(OFF.click + 0.05), size: 0.7, at: 'wifi'},
  {t: PRIV.click, size: 0.8, at: 'lock'},
  {t: END.land, size: 1.0, at: 'logo'},
  {t: END.triad[2], size: 0.4, at: 'triad'},
] as const;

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
    {t: ACT.out + 0.5, v: FREE_Y - FOCUS_Y, ease: E.whip},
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
