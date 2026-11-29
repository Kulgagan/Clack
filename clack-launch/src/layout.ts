// layout.ts: where things sit in each cut. Positions only; all timing lives in timeline.ts.
// The 9:16 cut keeps critical content inside the middle 75% (x 135–945, y 240–1680).
import type {Format} from './brand';
import {haloOnScreen, LOCKUP_BOX, TIP, type RingGeom} from './components/Logo';

type Pt = {x: number; y: number};

const FRAME = {wide: {w: 1920, h: 1080}, tall: {w: 1080, h: 1920}} as const;

/** Tip position that centres the whole lockup (cursor + halo + wordmark) at `c`. */
const tipForCentredLockup = (c: Pt, scale: number): Pt => ({
  x: c.x + (TIP.x - (LOCKUP_BOX.x + LOCKUP_BOX.w / 2)) * scale,
  y: c.y + (TIP.y - (LOCKUP_BOX.y + LOCKUP_BOX.h / 2)) * scale,
});

// ---------------------------------------------------------------------------
// 2. Reveal: the lockup, centred and large.
// ---------------------------------------------------------------------------
export const revealLayout = (f: Format) => {
  const {w, h} = FRAME[f];
  const scale = f === 'wide' ? 0.56 : 0.46; // ink 893 px wide / 734 px wide
  const rest = tipForCentredLockup({x: w / 2, y: h / 2}, scale);
  // the cursor glides in from below left, off frame
  const from = f === 'wide' ? {x: -260, y: h + 260} : {x: -220, y: h * 0.78 + 420};
  return {scale, rest, from};
};

/** The reveal's halo at rest: where the portal into the demo begins. */
export const revealHalo = (f: Format): RingGeom => {
  const {scale, rest} = revealLayout(f);
  return haloOnScreen(rest.x, rest.y, scale);
};

// ---------------------------------------------------------------------------
// 3. Demo: a stand-in editor on the paper; the buddy points at its Export button.
// World coordinates (before the camera). The camera ends scaled on the Export corner.
// ---------------------------------------------------------------------------
export const BUDDY_K = 2.3; // buddy px per pt (the app draws it in points)
export const DEMO_HALO_SCALE = 0.2; // logo source px -> world px, for the halo that settles on the buddy
export const HALO_OVER_BUDDY = {x: 28, y: -13}; // world px from the buddy's tip to the halo's centre

export const demoLayout = (f: Format) => {
  const wide = f === 'wide';
  const win = wide ? {x: 340, y: 228, w: 1240, h: 740} : {x: 135, y: 600, w: 810, h: 980};
  const exportBtn = {x: win.x + win.w - 44, y: win.y + 28}; // the icon's centre
  // the buddy's tip lands just below-right of the icon's centre, so the icon stays visible
  const target = {x: exportBtn.x + 9, y: exportBtn.y + 11};
  // the user's cursor rests just right of the poster's title: the bubble above it sits on clear
  // canvas, and after the push-in the cursor stays well above the caption
  const cursorFrom = wide ? {x: 1262, y: 566} : {x: 676, y: 1024};
  const cursorTo = wide ? {x: 1290, y: 524} : {x: 700, y: 984};
  const camera = wide
    ? {scale: 1.45, focus: target, anchor: {x: 1420, y: 340}}
    : {scale: 1.15, focus: target, anchor: {x: 730, y: 540}}; // keeps the Export label inside x <= 945
  const topRow = wide
    ? {keys: {x: 960, y: 118}, question: {x: 960, y: 118}, row: true}
    : {keys: {x: 540, y: 330}, question: {x: 540, y: 470}, row: false};
  const caption = wide ? {bottom: 1080 - 72} : {bottom: 1640};
  return {win, exportBtn, target, cursorFrom, cursorTo, camera, topRow, caption};
};

/** World -> screen at the end of the push-in. */
export const cameraEnd = (f: Format) => {
  const {camera} = demoLayout(f);
  return {
    scale: camera.scale,
    tx: camera.anchor.x - camera.focus.x * camera.scale,
    ty: camera.anchor.y - camera.focus.y * camera.scale,
  };
};

/** The halo that settles on the buddy at the end of the demo, on screen: the portal into the proof points. */
export const demoHalo = (f: Format): RingGeom => {
  const {target} = demoLayout(f);
  const cam = cameraEnd(f);
  const s = DEMO_HALO_SCALE * cam.scale;
  return {
    cx: (target.x + HALO_OVER_BUDDY.x) * cam.scale + cam.tx,
    cy: (target.y + HALO_OVER_BUDDY.y) * cam.scale + cam.ty,
    rx: 96.5 * s,
    ry: 30.75 * s,
    angle: -22.43,
    stroke: 20.3 * s,
  };
};

// ---------------------------------------------------------------------------
// 4. Proof points: a stacked list, the halo cursor as its marker.
// ---------------------------------------------------------------------------
export const PROOF_CURSOR_SCALE = 0.26; // logo source px -> screen px (arrow about 91 px tall)

export const proofLayout = (f: Format) => {
  const wide = f === 'wide';
  const s = PROOF_CURSOR_SCALE;
  const fontSize = wide ? 88 : 80;
  const textX = wide ? 452 : 316; // the lines' left edge
  // the vertical centre of each beat's text block
  const centres = wide ? [404, 540, 676] : [716, 960, 1204];
  // the cursor sits left of its line, its ink box (halo to tail) centred on the line
  const gap = wide ? 40 : 30;
  const tips = centres.map((cy) => ({
    x: textX - gap - (758 - TIP.x) * s,
    y: cy - ((354 + 845) / 2 - TIP.y) * s,
  }));
  return {fontSize, textX, centres, tips, s};
};

/** The proof cursor's halo after the last beat: the portal into the end card. */
export const proofHalo = (f: Format): RingGeom => {
  const {tips, s} = proofLayout(f);
  return haloOnScreen(tips[2].x, tips[2].y, s);
};

// ---------------------------------------------------------------------------
// 5. End card: the lockup, the tagline, the link.
// ---------------------------------------------------------------------------
export const endLayout = (f: Format) => {
  const wide = f === 'wide';
  const scale = wide ? 0.42 : 0.4; // lockup ink 670 px / 638 px wide
  const rest = tipForCentredLockup(wide ? {x: 960, y: 430} : {x: 540, y: 820}, scale);
  return {
    scale,
    rest,
    entry: proofLayout(f).tips[2], // the cursor starts where the last portal opened
    entryScale: PROOF_CURSOR_SCALE,
    wordPush: 40, // before the clack the wordmark sits this far left; the cursor knocks it home
    tagline: {y: wide ? 640 : 1040, fontSize: wide ? 60 : 56},
    link: {y: wide ? 740 : 1136, fontSize: wide ? 40 : 38},
  };
};
