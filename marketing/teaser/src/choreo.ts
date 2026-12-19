// choreo.ts: the buddy's whole performance as one function of time: where its tip is on screen, how
// big it is, where it looks, and what state it's in. It never leaves the frame, so it carries the
// eye across every scene change (the anchor the viewer tracks while everything else moves).
import {BuddyProps} from './parts/Buddy';
import {mix, RGB, Theme} from './lib/color';
import {arc, bezier, clamp, E, lerp, Pt, prog, spring} from './lib/ease';
import {ACT, camAt, CARD_X, CARD_Y, END, FREE, HOOK, OFF, PRIV} from './timeline';
import {dragPos, FIELD, ringDrawn, ringPoint, TOGGLE, U} from './scenes/Act';
import {WHEEL} from './scenes/Free';
import {LOCK} from './scenes/Private';
import {offPt, REPLY, toScreen, WIFI_TOGGLE} from './scenes/Local';
import {by} from './format';
import {HALO_END, K_END, TIP_END, HANDOFF} from './scenes/End';
import {HALO} from './parts/Buddy';

export type Themes = {sky: Theme; iris: Theme; rose: Theme; amber: Theme; mint: Theme; lime: Theme; paper: Theme};

const GC = 8.5; // the dart's visual centre, in points from the tip
const flightEase = bezier(0.72, 0, 0.16, 1); // a whip with a soft landing: leaves late, lands long
const tipFromCentre = (c: Pt, k: number, rotDeg: number): Pt => {
  // rotating about the tip by rot must leave the centre where it is
  const r = (rotDeg * Math.PI) / 180;
  const ox = GC * k;
  const oy = GC * k;
  return {x: c.x - (ox * Math.cos(r) - oy * Math.sin(r)), y: c.y - (ox * Math.sin(r) + oy * Math.cos(r))};
};
const turn = (t: number, t0: number, delta: number) => delta * spring(t - t0, 0.26, 0.58);
const press = (t: number, at: number, hold = 0.07) =>
  clamp(prog(t, at - 0.025, at + 0.01)) * (1 - E.out(prog(t, at + hold, at + hold + 0.08)));

type Pose = {x: number; y: number; k: number; rot: number};

// ---- poses, scene by scene ------------------------------------------------------------------------
const HOOK_K = by(11.5, 9.6);
const HOOK_C = by({x: 540, y: 1070}, {x: 960, y: 724});
const hookPose = (t: number): Pose => {
  const rise = spring(t - HOOK.rise, 0.62, 0.66);
  const c = {x: HOOK_C.x, y: lerp(by(2150, 1320), HOOK_C.y, rise)};
  const rot = 26 + turn(t, HOOK.lookL, -40) + turn(t, HOOK.lookR, 84) + turn(t, HOOK.lookBack, -40);
  const tip = tipFromCentre(c, HOOK_K, rot);
  return {x: tip.x, y: tip.y, k: HOOK_K, rot};
};

const ACT_K = by(5.2, 5.0);
// world-space targets for the tip on each card
const A_TIP = {x: CARD_X(0) + (TOGGLE.x - 30) * U, y: CARD_Y + (TOGGLE.y + 6) * U};
const B_TIP = {x: CARD_X(1) + (FIELD.textX + 40) * U, y: CARD_Y + 8 * U};
const B_PARK = {x: CARD_X(1) + 215 * U, y: CARD_Y + 100 * U};
const C_TIP = (t: number) => {
  const p = dragPos(t);
  return {x: CARD_X(2) + (p.x + 14) * U, y: CARD_Y + (p.y + 8) * U};
};
const D_TIP = (u: number) => {
  const p = ringPoint(u);
  return {x: CARD_X(3) + p.x * U, y: CARD_Y + p.y * U};
};
const D_PARK = {x: CARD_X(3) + 250 * U, y: CARD_Y - 40 * U};

const FREE_K = by(4.6, 5.4);
const FREE_TIP = {x: WHEEL.x - GC * FREE_K, y: WHEEL.y - GC * FREE_K};

/** Fly between two world points: progress, eased, on a slight arc. */
const fly = (t: number, t0: number, t1: number, a: Pt, b: Pt, bend = -0.14) => arc(a, b, flightEase(prog(t, t0, t1)), bend);

const worldPose = (t: number): Pose => {
  // Hook, then the flight to the switch
  if (t < HOOK.out) return hookPose(t);
  const h = hookPose(HOOK.out);
  const t0 = HOOK.out + 0.02;
  const t1 = ACT.aClick - 0.05;
  if (t < t1) {
    const u = flightEase(prog(t, t0, t1));
    const a = {x: h.x, y: h.y};
    const p = arc(a, A_TIP, u, -0.12);
    // anticipation: a small dip back before it goes
    const back = Math.sin(Math.PI * clamp(prog(t, HOOK.out - 0.06, HOOK.out + 0.1))) * 18;
    return {x: p.x - back, y: p.y + back * 0.4, k: lerp(HOOK_K, ACT_K, E.out(prog(t, t0, t1))), rot: lerp(h.rot, 0, E.out(prog(t, t0, t1 - 0.05)))};
  }
  // A: click the switch, then on to the field
  if (t < ACT.pan[1]) return {...A_TIP, k: ACT_K, rot: 0};
  if (t < ACT.bClick - 0.04) {
    const p = fly(t, ACT.pan[1] - 0.02, ACT.bClick - 0.04, A_TIP, B_TIP);
    return {...p, k: ACT_K, rot: 0};
  }
  // B: click into the field, step aside while it types
  if (t < ACT.pan[2]) {
    const p = arc(B_TIP, B_PARK, E.out(prog(t, ACT.bType - 0.01, ACT.bType + 0.18)), 0.2);
    return {...p, k: ACT_K, rot: 0};
  }
  // to the photo
  const cArrive = ACT.cGrab - 0.04;
  if (t < cArrive) {
    const p = fly(t, ACT.pan[2] - 0.02, cArrive, B_PARK, C_TIP(cArrive));
    return {...p, k: ACT_K, rot: 0};
  }
  // C: drag it into the folder
  if (t < ACT.pan[3]) return {...C_TIP(t), k: ACT_K, rot: 0};
  // to the chart
  const dArrive = ACT.dCircle;
  if (t < dArrive) {
    const p = fly(t, ACT.pan[3] - 0.02, dArrive, C_TIP(ACT.pan[3]), D_TIP(0));
    return {...p, k: ACT_K, rot: 0};
  }
  // D: draw the circle, then step back to admire it
  const dEnd = ACT.dCircle + ACT.dCircleDur;
  if (t < dEnd) return {...D_TIP(ringDrawn(t)), k: ACT_K, rot: 0};
  if (t < ACT.out) {
    const p = arc(D_TIP(1), D_PARK, E.out(prog(t, dEnd, dEnd + 0.2)), 0.2);
    return {...p, k: ACT_K, rot: 0};
  }
  // down into the wheel
  const fIn = ACT.out + 0.5;
  if (t < fIn) {
    const p = fly(t, ACT.out - 0.02, fIn, D_PARK, FREE_TIP, 0.1);
    return {...p, k: lerp(ACT_K, FREE_K, E.out(prog(t, ACT.out, fIn))), rot: 0};
  }
  // Free: it nods as each row clicks into place, and thinks while the price rolls
  let nod = 0;
  let wob = 0;
  for (const s of [FREE.step1, FREE.step2]) {
    const q = prog(t, s, s + 0.26);
    nod += Math.sin(Math.PI * q) * (q > 0 && q < 1 ? 1 : 0);
    wob += Math.sin(2 * Math.PI * q) * (q > 0 && q < 1 ? 1 : 0);
  }
  return {x: FREE_TIP.x, y: FREE_TIP.y - nod * 9, k: FREE_K, rot: wob * 5};
};

const OFF_K = by(4.0, 5.4); // in display units
const OFF_C = offPt(960, by(760, 650));
const TOGGLE_TIP = offPt(WIFI_TOGGLE.x + 26, WIFI_TOGGLE.y + 8);
const REPLY_TIP = offPt(REPLY.left + by(34, -78), REPLY.y - by(118, 74));

const stagePose = (t: number): Pose => {
  // Offline, in frame coords (the stage maps them to screen once it pulls back)
  if (t < OFF.card + 0.12) {
    // dive in from the wheel to its resting place on the (zoomed-in) display
    const from = {x: WHEEL.x - camAt(t).x, y: WHEEL.y - camAt(t).y};
    const u = E.emph(prog(t, FREE.out, OFF.card + 0.12));
    const s0 = toScreen(OFF.card + 0.12, OFF_C.x, OFF_C.y);
    const c = {x: lerp(from.x, s0.x, u), y: lerp(from.y, s0.y, u)};
    const k = lerp(FREE_K, OFF_K * s0.s, u);
    const tip = tipFromCentre(c, k, 0);
    return {x: tip.x, y: tip.y, k, rot: 0};
  }
  const rest = tipFromCentre(OFF_C, OFF_K, 0);
  let p: Pt;
  if (t < OFF.click - 0.04) p = fly(t, OFF.card + 0.16, OFF.click - 0.04, rest, TOGGLE_TIP, 0.14);
  else if (t < OFF.busy) p = fly(t, OFF.prompt - 0.1, OFF.busy - 0.02, TOGGLE_TIP, REPLY_TIP, -0.18);
  else p = REPLY_TIP;
  // it watches the arcs fall, and later looks up at your things lifting off
  const rot = turn(t, OFF.drop[0], 28) + turn(t, OFF.slash + 0.1, -28) + turn(t, PRIV.rise + 0.04, 40) + turn(t, PRIV.catch + 0.08, -40);
  const s = toScreen(t, p.x, p.y);
  return {x: s.x, y: s.y, k: OFF_K * s.s, rot};
};

// the keyhole: the buddy sits in the lock's body
const KEY_K = 3.1;
const KEY_C = {x: LOCK.x, y: LOCK.y + 10};
const keyPose = (t: number): Pose => {
  const from = stagePose(PRIV.lock);
  const u = flightEase(prog(t, PRIV.lock, PRIV.lock + 0.26));
  const k = lerp(from.k, KEY_K, u);
  const tip = tipFromCentre(KEY_C, KEY_K, 0);
  const p = arc({x: from.x, y: from.y}, tip, u, 0.25);
  return {x: p.x, y: p.y, k, rot: lerp(from.rot, 0, u)};
};

// the launch, a twirl, and the landing as the logo's arrow
const endPose = (t: number): Pose => {
  const a = keyPose(END.launch);
  const u = bezier(0.42, 0, 0.3, 1)(prog(t, END.launch + 0.02, END.land));
  // a cubic Bezier up and out toward the camera, then down onto the mark
  const P0 = {x: a.x, y: a.y};
  const P1 = by({x: 940, y: 420}, {x: 1480, y: 70});
  const P2 = by({x: 180, y: 380}, {x: 640, y: 80});
  const P3 = TIP_END;
  const m = 1 - u;
  const x = m * m * m * P0.x + 3 * m * m * u * P1.x + 3 * m * u * u * P2.x + u * u * u * P3.x;
  const y = m * m * m * P0.y + 3 * m * m * u * P1.y + 3 * m * u * u * P2.y + u * u * u * P3.y;
  const k = lerp(KEY_K, K_END, u) + 7 * Math.sin(Math.PI * u) * (1 - u * 0.3);
  const rot = -360 * E.move(prog(t, END.launch + 0.06, END.land - 0.06));
  return {x, y, k, rot};
};

export const poseAt = (t: number): Pose => {
  if (t < FREE.out) {
    const w = worldPose(t);
    const cam = camAt(t);
    return {x: w.x - cam.x, y: w.y - cam.y, k: w.k, rot: w.rot};
  }
  if (t < PRIV.lock) return stagePose(t);
  if (t < END.launch) return keyPose(t);
  if (t < END.land) return endPose(t);
  return {...TIP_END, k: K_END, rot: 0};
};

// ---- colour and state --------------------------------------------------------------------------------
export const colorAt = (t: number, th: Themes): RGB => {
  let c = th.sky.accent;
  c = mix(c, th.iris.accent, E.move(prog(t, HOOK.out + 0.06, HOOK.out + 0.36)));
  c = mix(c, th.rose.accent, E.move(prog(t, ACT.out + 0.08, ACT.out + 0.38)));
  c = mix(c, th.amber.accent, E.move(prog(t, FREE.out + 0.04, FREE.out + 0.3)));
  c = mix(c, th.lime.accent, E.move(prog(t, PRIV.lock + 0.08, PRIV.lock + 0.3)));
  c = mix(c, th.paper.accent, E.move(prog(t, END.launch + 0.1, END.launch + 0.32)));
  return c;
};

export const buddyAt = (t: number, th: Themes): BuddyProps => {
  const dt = 1 / 240;
  const p = poseAt(t);
  const q = poseAt(t - dt);
  const vx = (p.x - q.x) / dt;
  const vy = (p.y - q.y) / dt;
  const speed = Math.hypot(vx, vy);
  const angle = (Math.atan2(vy, vx) * 180) / Math.PI;

  // the halo: drops on in the hook, rides along, steps aside for the lock, drops on again at the end
  const haloIn = spring(t - HOOK.halo, 0.3, 0.6);
  const haloDrop = -10 * (1 - spring(t - HOOK.halo, 0.36, 0.42));
  const haloOff = 1 - E.in(prog(t, PRIV.lock - 0.05, PRIV.lock + 0.12));
  const haloEnd = spring(t - END.halo, 0.3, 0.6);
  const endDrop = -14 * (1 - spring(t - END.halo, 0.34, 0.4));
  const atEnd = t >= END.launch;
  const halo = atEnd ? haloEnd : haloIn * haloOff;
  const morph = E.move(prog(t, END.launch + 0.2, END.land - 0.02));
  const lag = {x: clamp((-vx / p.k) * 0.012, -2.6, 2.6), y: clamp((-vy / p.k) * 0.012, -2.6, 2.6)};
  const haloOffset = {
    x: lag.x + morph * (HALO_END.cx - HALO.cx),
    y: lag.y + (atEnd ? endDrop : haloDrop) + morph * (HALO_END.cy - HALO.cy),
  };

  // busy: thinking in the hook, while the price rolls, and while it works offline
  const busy = Math.max(
    E.out(prog(t, HOOK.busy, HOOK.busy + 0.14)) * (1 - E.in(prog(t, HOOK.out - 0.02, HOOK.out + 0.1))),
    E.out(prog(t, FREE.spin, FREE.spin + 0.12)) * (1 - E.in(prog(t, FREE.zero - 0.06, FREE.zero + 0.02))),
    E.out(prog(t, OFF.busy, OFF.busy + 0.12)) * (1 - E.in(prog(t, OFF.done - 0.05, OFF.done + 0.03))),
  );
  const dotsAt = t < HOOK.out + 0.2 ? HOOK.busy + 0.03 : t < FREE.land + 0.1 ? FREE.spin + 0.03 : OFF.busy + 0.03;
  const celebrateAt = t < ACT.out ? ACT.dDone : t < FREE.out ? FREE.zero : t < PRIV.lock ? OFF.done : t < END.launch ? PRIV.click : undefined;

  const inkiness = E.move(prog(t, END.land - 0.07, END.land + 0.05));
  const landing = t > END.land ? 1 - spring(t - END.land, 0.22, 0.45) : 0;
  const clicks = Math.max(
    press(t, ACT.aClick),
    press(t, ACT.bClick),
    t > ACT.cGrab - 0.03 && t < ACT.cDrop + 0.08 ? press(t, ACT.cGrab, ACT.cDrop - ACT.cGrab) : 0,
    press(t, OFF.click),
    landing * 0.6,
  );
  const glowBase = t < HOOK.out ? 0.9 : t < FREE.out ? 0.62 : t < PRIV.lock ? 0.8 : 0.85;
  return {
    t,
    x: p.x,
    y: p.y,
    k: p.k,
    rot: p.rot,
    color: colorAt(t, th),
    glow: glowBase * (1 - inkiness),
    pulse: t < HOOK.out ? 0.55 : t > OFF.done && t < PRIV.lock ? 0.5 : 0.15,
    busy,
    dotsAt,
    celebrateAt,
    halo,
    haloOffset,
    stretch: {angle: angle - p.rot, amount: clamp(speed / 6500, 0, 0.3)},
    morph,
    inkiness,
    press: clicks,
    opacity: 1 - E.out(prog(t, HANDOFF, HANDOFF + 0.14)),
    mblur: {angle, px: (speed / 240) * 0.5},
  };
};
