// Local.tsx: the Mac stage, for three beats.
//  Offline (10.2-13.1 s, amber): "No Wi-Fi?" The buddy switches the Wi-Fi off itself (the arcs fall,
//    a slash draws through the glyph). You ask it something; it thinks and the answer writes itself.
//    "Still works."
//  Local (13.1-15.1 s): the camera pulls back and all of that was on a Mac's screen. A cloud tethered to
//    the laptop is cut loose and drifts off. "Runs on your Mac."
//  Private (15.1-17.2 s) plays on the same stage (Private.tsx).
// The pull-back is real geometry: the laptop is built around the full frame from the start, just
// outside it, so the camera can only find it by moving back.
import React from 'react';
import {AbsoluteFill} from 'remotion';
import {css, mix, Theme, TINT, WHITE} from '../lib/color';
import {clamp, E, lerp, prog, spring} from '../lib/ease';
import {SERIF} from '../lib/font';
import {Letters} from '../parts/Letters';
import {C, END, LOCAL, OFF, PRIV} from '../timeline';
import {by, TALL} from '../format';

// The stage's content is the Mac's display, designed at 1920 x 1080 (SW x SH, centre SC). In 16:9 it
// starts as the whole frame; in 9:16 it starts zoomed in so its height fills the frame, and the offline
// scene plays in the middle of it, as a column.
export const SW = 1920;
export const SH = 1080;
export const SC = {x: SW / 2, y: SH / 2};
const S0 = by(1920 / SH, 1); // the display's scale before the pull-back
// the laptop's display in its final place on screen (16:9)
export const DISPLAY = by({cx: 540, cy: 840, w: 900}, {cx: 960, cy: 420, w: 780});
export const S_FINAL = DISPLAY.w / SW;
export const DISPLAY_H = (DISPLAY.w * 9) / 16;
/** The offline UI's own scale inside the display (narrower in 9:16, where only the middle shows). */
export const OFF_S = by(0.82, 1);
/** A point of the offline UI's layout, in display coordinates. */
export const offPt = (x: number, y: number) => ({x: SC.x + (x - SC.x) * OFF_S, y: SC.y + (y - SC.y) * OFF_S});

/** The pull-back: 0 = the frame is the display, 1 = the laptop sits in frame. */
export const pullAt = (t: number) => E.whip(prog(t, LOCAL.pull, LOCAL.pull + LOCAL.pullDur));
/** The end's push past the laptop: 0..1. */
export const pushAt = (t: number) => E.in(prog(t, END.launch + 0.04, END.launch + 0.38));

/** The stage transform: content (1920 x 1080 frame coords) to screen. */
export const stage = (t: number) => {
  const p = pullAt(t);
  const push = pushAt(t);
  const s = lerp(S0, S_FINAL, p) * (1 + 2.2 * push);
  const cx = lerp(C.x, DISPLAY.cx, p);
  const cy = lerp(C.y, DISPLAY.cy, p) - push * 60;
  return {s, cx, cy, p, push};
};
/** Blur (px) for the stage's own motion between sub-frames: its scale's rate times a typical radius. */
export const stageBlur = (t: number) => {
  const h = 1 / 960;
  const a = stage(t - h);
  const b = stage(t + h);
  const rate = Math.abs(Math.log(b.s) - Math.log(a.s)) / (2 * h);
  const move = Math.hypot(b.cx - a.cx, b.cy - a.cy) / (2 * h);
  return ((rate * 1100 + move) / 240) * 0.55;
};
export const toScreen = (t: number, x: number, y: number) => {
  const g = stage(t);
  return {x: g.cx + (x - SC.x) * g.s, y: g.cy + (y - SC.y) * g.s, s: g.s};
};

// ---- Offline: the Wi-Fi card ---------------------------------------------------------------------
export const WIFI_CARD = {x: 960, y: by(404, 390), w: 660, h: 160};
export const WIFI_TOGGLE = {x: WIFI_CARD.x + 222, y: WIFI_CARD.y, w: 150, h: 86};
export const wifiOff = (t: number) => spring(t - OFF.click - 0.03, 0.34, 0.66);

const WifiCard: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  const appear = spring(t - OFF.card, 0.42, 0.72);
  if (appear < 0.003) return null;
  const off = clamp(wifiOff(t));
  const deep = mix(th.accent, th.ink, 0.12);
  const glyph = mix(deep, mix(th.ink, WHITE, 0.62), off);
  const arcs = [3, 2, 1].map((n, i) => ({n, q: E.in(prog(t, OFF.drop[i], OFF.drop[i] + 0.2))}));
  const slash = E.out(prog(t, OFF.slash, OFF.slash + 0.18));
  const knobR = WIFI_TOGGLE.h / 2 - 8;
  const travel = WIFI_TOGGLE.w - WIFI_TOGGLE.h;
  const knobX = WIFI_TOGGLE.w / 2 - WIFI_TOGGLE.h / 2 - travel * off;
  const squash = 1 + 0.18 * Math.sin(Math.PI * off);
  const track = mix(th.accent, mix(th.ink, WHITE, 0.86), off);
  const offLabel = E.out(prog(t, OFF.drop[2], OFF.drop[2] + 0.3));
  return (
    <div
      style={{
        position: 'absolute',
        left: WIFI_CARD.x - WIFI_CARD.w / 2,
        top: WIFI_CARD.y - WIFI_CARD.h / 2,
        width: WIFI_CARD.w,
        height: WIFI_CARD.h,
        borderRadius: 48,
        background: 'linear-gradient(170deg, rgba(255,255,255,0.95), rgba(255,255,255,0.8))',
        boxShadow: `0 34px 80px ${css(mix(th.accent, WHITE, 0.2), 0.28)}, inset 0 2px 0 #fff`,
        transform: `translateY(${(1 - appear) * 60}px) scale(${0.85 + 0.15 * appear})`,
        opacity: clamp(appear * 1.5),
      }}
    >
      {/* the Wi-Fi glyph: arcs fall away, then a slash */}
      <svg width={1} height={1} style={{position: 'absolute', left: 104, top: 96, overflow: 'visible'}}>
        {arcs.map(({n, q}) => {
          const r = 14 + n * 20;
          const a0 = (-135 * Math.PI) / 180;
          const a1 = (-45 * Math.PI) / 180;
          return (
            <path
              key={n}
              d={`M${Math.cos(a0) * r} ${Math.sin(a0) * r} A${r} ${r} 0 0 1 ${Math.cos(a1) * r} ${Math.sin(a1) * r}`}
              fill="none"
              stroke={css(glyph)}
              strokeWidth={11}
              strokeLinecap="round"
              opacity={1 - q}
              transform={`translate(0 ${q * 26})`}
            />
          );
        })}
        <circle cx={0} cy={0} r={8} fill={css(glyph)} />
        {slash > 0.001 ? (
          <line x1={-40} y1={-70} x2={-40 + 80 * slash} y2={-70 + 86 * slash} stroke={css(deep)} strokeWidth={10} strokeLinecap="round" />
        ) : null}
      </svg>
      <div style={{position: 'absolute', left: 190, top: WIFI_CARD.h / 2, transform: 'translateY(-54%)', fontFamily: SERIF, fontSize: 62, color: css(th.ink), whiteSpace: 'nowrap'}}>
        Wi‑Fi
        <span style={{display: 'inline-block', marginLeft: 22, fontSize: 40, color: css(th.ink, 0.5), opacity: offLabel, transform: `translateY(${(1 - offLabel) * 10}px)`}}>Off</span>
      </div>
      <div
        style={{
          position: 'absolute',
          left: WIFI_CARD.w / 2 + 222 - WIFI_TOGGLE.w / 2,
          top: WIFI_CARD.h / 2 - WIFI_TOGGLE.h / 2,
          width: WIFI_TOGGLE.w,
          height: WIFI_TOGGLE.h,
          borderRadius: WIFI_TOGGLE.h / 2,
          background: css(track),
          boxShadow: 'inset 0 2px 6px rgba(0,0,0,0.08)',
        }}
      >
        <div
          style={{
            position: 'absolute',
            left: WIFI_TOGGLE.w / 2 + knobX - knobR * squash,
            top: 8,
            width: knobR * 2 * squash,
            height: knobR * 2,
            borderRadius: knobR,
            background: '#fff',
            boxShadow: '0 4px 10px rgba(0,0,0,0.16)',
          }}
        />
      </div>
    </div>
  );
};

// ---- Offline: you ask, it answers -------------------------------------------------------------------
export const PROMPT = {right: by(1268, 1330), y: by(588, 608)};
export const REPLY = {left: by(652, 640), y: by(752, 770), w: 560, h: 150};
const Chat: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  const ask = spring(t - OFF.prompt, 0.36, 0.66);
  const rep = spring(t - OFF.reply, 0.36, 0.7);
  const check = spring(t - OFF.done, 0.32, 0.55);
  const lines = [0.92, 0.78, 0.55];
  return (
    <>
      {ask > 0.003 ? (
        <div
          style={{
            position: 'absolute',
            right: SW - PROMPT.right,
            top: PROMPT.y,
            transform: `translateY(-50%) scale(${0.6 + 0.4 * ask})`,
            transformOrigin: '100% 100%',
            opacity: clamp(ask * 1.6),
            padding: '22px 34px 24px',
            borderRadius: '40px 40px 12px 40px',
            background: `linear-gradient(160deg, ${css(mix(th.accent, WHITE, 0.2))}, ${css(th.accent)})`,
            boxShadow: `0 20px 50px ${css(th.accent, 0.3)}`,
            fontFamily: SERIF,
            fontSize: 46,
            lineHeight: 1,
            color: css(mix(th.ink, th.accent, 0.35)),
            whiteSpace: 'nowrap',
          }}
        >
          Summarize my notes
        </div>
      ) : null}
      {rep > 0.003 ? (
        <div
          style={{
            position: 'absolute',
            left: REPLY.left,
            top: REPLY.y - REPLY.h / 2,
            width: REPLY.w,
            height: REPLY.h,
            borderRadius: '40px 40px 40px 12px',
            background: 'linear-gradient(170deg, rgba(255,255,255,0.96), rgba(255,255,255,0.84))',
            boxShadow: `0 24px 60px ${css(mix(th.accent, WHITE, 0.2), 0.28)}, inset 0 2px 0 #fff`,
            transform: `scale(${0.6 + 0.4 * rep})`,
            transformOrigin: '0% 100%',
            opacity: clamp(rep * 1.6),
          }}
        >
          {lines.map((w, i) => {
            const g = E.out(prog(t, OFF.reply + 0.08 + i * 0.12, OFF.reply + 0.34 + i * 0.12));
            return (
              <div
                key={i}
                style={{
                  position: 'absolute',
                  left: 40,
                  top: 34 + i * 32,
                  width: (REPLY.w - 80) * w * g,
                  height: 16,
                  borderRadius: 8,
                  background: css(mix(th.accent, WHITE, 0.45 + i * 0.1)),
                }}
              />
            );
          })}
          {check > 0.003 ? (
            <div
              style={{
                position: 'absolute',
                right: -26,
                top: -26,
                width: 78,
                height: 78,
                borderRadius: 39,
                background: `linear-gradient(155deg, ${css(mix(th.accent, WHITE, 0.2))}, ${css(th.accent)})`,
                boxShadow: `0 12px 30px ${css(th.accent, 0.35)}`,
                transform: `scale(${check})`,
              }}
            >
              <svg viewBox="0 0 100 100" width={78} height={78}>
                <path d="M30 52 L45 66 L72 36" fill="none" stroke="#fff" strokeWidth={11} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={`${E.out(prog(t, OFF.done + 0.05, OFF.done + 0.25))} 1`} />
              </svg>
            </div>
          ) : null}
        </div>
      ) : null}
    </>
  );
};

const Ground: React.FC<{th: Theme}> = ({th}) => (
  <AbsoluteFill
    style={{
      background: `linear-gradient(180deg, ${css(th.top)} 0%, ${css(th.top)} 18%, ${css(th.mid)} 52%, ${css(th.bottom)} 100%)`,
    }}
  >
    <AbsoluteFill
      style={{
        background: `radial-gradient(ellipse 62% 58% at 50% 118%, ${css(th.pool, 0.95)} 0%, ${css(th.pool, 0.55)} 38%, ${css(th.pool, 0)} 72%)`,
      }}
    />
  </AbsoluteFill>
);

/** The rest of the desktop, faded in as the camera pulls back: it was a Mac all along. A menu bar (with
 * the Wi-Fi icon still off), a dock, a few files. Generic shapes, in the scene's tints. */
const Desktop: React.FC<{t: number; th: Theme; p: number}> = ({t, th, p}) => {
  const a = E.out(prog(p, 0.25, 0.95));
  if (a <= 0.001) return null;
  const ink = css(th.ink, 0.55);
  const bar = (x: number, w: number) => (
    <div key={x} style={{position: 'absolute', left: x, top: 14, width: w, height: 10, borderRadius: 5, background: ink, opacity: 0.55}} />
  );
  const dockTints = ['sky', 'iris', 'rose', 'amber', 'mint', 'lime', 'ember'] as const;
  const icon = 64;
  const gap = 14;
  const dockW = dockTints.length * icon + (dockTints.length + 1) * gap;
  const rise = (1 - a) * 40;
  return (
    <div style={{position: 'absolute', inset: 0, opacity: a}}>
      <div style={{position: 'absolute', left: 0, top: 0, width: SW, height: 38, background: 'rgba(255,255,255,0.55)', backdropFilter: 'blur(8px)', transform: `translateY(${-rise * 0.4}px)`}}>
        <div style={{position: 'absolute', left: 26, top: 11, width: 16, height: 16, borderRadius: 8, background: ink}} />
        {bar(64, 58)}
        {bar(140, 40)}
        {bar(198, 44)}
        {bar(260, 50)}
        <svg style={{position: 'absolute', left: SW - 240, top: 8}} width={30} height={22} viewBox="0 0 30 22">
          <path d="M3 9 Q15 -1 27 9 M7.5 13 Q15 6.5 22.5 13 M11.5 17 Q15 14 18.5 17" stroke={ink} strokeWidth={2.6} fill="none" strokeLinecap="round" opacity={0.45} />
          <path d="M5 20 L25 2" stroke={ink} strokeWidth={2.6} strokeLinecap="round" />
        </svg>
        {bar(SW - 196, 30)}
        {bar(SW - 150, 110)}
      </div>
      {[0, 1, 2].map((i) => (
        <div key={i} style={{position: 'absolute', left: SW - 140, top: 90 + i * 132, width: 76, height: 100, transform: `translateX(${rise * (1 + i * 0.3)}px)`}}>
          <div style={{position: 'absolute', left: 14, top: 0, width: 48, height: 62, borderRadius: 8, background: 'rgba(255,255,255,0.92)', boxShadow: `0 4px 12px ${css(th.ink, 0.12)}`}}>
            <div style={{position: 'absolute', left: 10, top: 16, width: 28, height: 5, borderRadius: 3, background: css(th.accent, 0.55)}} />
            <div style={{position: 'absolute', left: 10, top: 28, width: 22, height: 5, borderRadius: 3, background: css(th.ink, 0.18)}} />
            <div style={{position: 'absolute', left: 10, top: 40, width: 26, height: 5, borderRadius: 3, background: css(th.ink, 0.18)}} />
          </div>
          <div style={{position: 'absolute', left: 10, top: 74, width: 56, height: 9, borderRadius: 5, background: css(th.ink, 0.3)}} />
        </div>
      ))}
      <div
        style={{
          position: 'absolute',
          left: SC.x - dockW / 2,
          top: SH - icon - 2 * gap - 12,
          width: dockW,
          height: icon + 2 * gap,
          borderRadius: 28,
          background: 'rgba(255,255,255,0.5)',
          boxShadow: `inset 0 1.5px 0 rgba(255,255,255,0.9), 0 10px 30px ${css(th.ink, 0.1)}`,
          transform: `translateY(${rise}px)`,
        }}
      >
        {dockTints.map((k, i) => {
          const c = TINT[k];
          return (
            <div
              key={k}
              style={{
                position: 'absolute',
                left: gap + i * (icon + gap),
                top: gap,
                width: icon,
                height: icon,
                borderRadius: 16,
                background: `linear-gradient(160deg, ${css(mix(c, WHITE, 0.45))}, ${css(c)})`,
                boxShadow: `inset 0 1.5px 0 rgba(255,255,255,0.6)`,
              }}
            />
          );
        })}
      </div>
    </div>
  );
};

/** The laptop and what's on its screen. */
export const MacStage: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  if (t < OFF.dive + 0.1 || t > END.launch + 0.45) return null;
  const g = stage(t);
  const fadeAway = 1 - E.in(prog(t, END.launch + 0.12, END.launch + 0.4));
  const bz = 15 / S_FINAL; // bezel, in frame units
  const rOuter = 24 / S_FINAL;
  const rInner = 12 / S_FINAL;
  const baseW = 1040 / S_FINAL;
  const baseH = 26 / S_FINAL;
  const showLaptop = g.p > 0.001;
  const dim = 1 - 0.85 * E.move(prog(t, PRIV.catch, PRIV.lock + 0.1)); // the screen steps back for the lock
  const blur = g.push * 10 + stageBlur(t);
  return (
    <AbsoluteFill style={{opacity: fadeAway, filter: blur > 0.4 ? `blur(${blur.toFixed(2)}px)` : undefined}}>
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          width: SW,
          height: SH,
          transformOrigin: '0 0',
          transform: `translate(${g.cx}px, ${g.cy}px) scale(${g.s}) translate(${-SC.x}px, ${-SC.y}px)`,
        }}
      >
        {showLaptop ? (
          <>
            <div
              style={{
                position: 'absolute',
                left: SC.x - baseW * 0.46,
                top: SH + bz + baseH * 0.6,
                width: baseW * 0.92,
                height: 90 / S_FINAL,
                borderRadius: '50%',
                background: `radial-gradient(ellipse closest-side, ${css(mix(th.ink, th.accent, 0.3), 0.22)}, rgba(0,0,0,0))`,
              }}
            />
            <div
              style={{
                position: 'absolute',
                left: SC.x - baseW / 2,
                top: SH + bz - 2,
                width: baseW,
                height: baseH,
                borderRadius: `${8 / S_FINAL}px ${8 / S_FINAL}px ${baseH * 0.6}px ${baseH * 0.6}px`,
                background: 'linear-gradient(180deg, #F2F3F6 0%, #D9DBE1 45%, #B8BBC4 100%)',
                boxShadow: `inset 0 ${2 / S_FINAL}px 0 rgba(255,255,255,0.9)`,
              }}
            />
            <div
              style={{
                position: 'absolute',
                left: SC.x - 80 / S_FINAL,
                top: SH + bz - 2,
                width: 160 / S_FINAL,
                height: 8 / S_FINAL,
                borderRadius: `0 0 ${8 / S_FINAL}px ${8 / S_FINAL}px`,
                background: 'linear-gradient(180deg, #C4C7CF, #D8DAE0)',
              }}
            />
            <div
              style={{
                position: 'absolute',
                left: -bz,
                top: -bz,
                width: SW + 2 * bz,
                height: SH + 2 * bz,
                borderRadius: rOuter,
                background: '#1C1C1F',
                boxShadow: `0 0 0 ${2 / S_FINAL}px #3A3A3E, 0 ${30 / S_FINAL}px ${80 / S_FINAL}px ${css(mix(th.ink, th.accent, 0.3), 0.18)}`,
              }}
            />
          </>
        ) : null}
        <div
          style={{
            position: 'absolute',
            left: 0,
            top: 0,
            width: SW,
            height: SH,
            overflow: 'hidden',
            borderRadius: showLaptop ? rInner * g.p : 0,
          }}
        >
          {t >= LOCAL.pull - 0.02 ? <Ground th={th} /> : null}
          <div style={{position: 'absolute', inset: 0, opacity: dim}}>
            <Letters text="No Wi‑Fi?" t={t} at={OFF.ask} x={960} y={by(182, 168)} size={by(88, 104)} color={th.ink} alpha={0.92} stagger={0.045} dur={0.65} blur={20} rise={0.4} out={OFF.askOut} outDur={0.26} outStagger={0.025} outDy={-50} />
            <Letters text="Still works." by="word" t={t} at={OFF.still} x={960} y={by(182, 168)} size={by(88, 104)} color={th.ink} alpha={0.92} stagger={0.1} dur={0.65} blur={20} rise={0.4} />
            <div style={{position: 'absolute', inset: 0, transformOrigin: `${SC.x}px ${SC.y}px`, transform: TALL ? `scale(${OFF_S})` : undefined}}>
              <WifiCard t={t} th={th} />
              <Chat t={t} th={th} />
            </div>
          </div>
          {showLaptop ? <Desktop t={t} th={th} p={g.p} /> : null}
          {showLaptop ? (
            <div
              style={{
                position: 'absolute',
                left: SC.x - 70 / S_FINAL,
                top: 0,
                width: 140 / S_FINAL,
                height: 14 / S_FINAL,
                borderRadius: `0 0 ${7 / S_FINAL}px ${7 / S_FINAL}px`,
                background: '#1C1C1F',
              }}
            />
          ) : null}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ---- Local: the cloud, cut loose --------------------------------------------------------------------
const CLOUD = by({x: 820, y: 430}, {x: 1560, y: 128});
const TETHER_END = {x: DISPLAY.cx + DISPLAY.w / 2 - 30, y: DISPLAY.cy - DISPLAY_H / 2 + 10};
const cloudPath = 'M30 78 C10 78 4 58 18 48 C14 28 36 16 52 26 C60 8 92 8 100 30 C118 26 132 42 124 58 C138 66 130 82 114 80 Z';

/** The cloud and its tether, in screen space around the laptop. Moves with the stage's push. */
export const CloudCut: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  if (t < LOCAL.cloud - 0.05 || t > LOCAL.gone + 0.5) return null;
  const inA = spring(t - LOCAL.cloud, 0.42, 0.72);
  const cut = prog(t, LOCAL.snip, LOCAL.snip + 0.35);
  const away = E.in(prog(t, LOCAL.snip + 0.12, LOCAL.gone + 0.3));
  const strike = E.out(prog(t, LOCAL.snip + 0.06, LOCAL.snip + 0.26));
  const draw = E.out(prog(t, LOCAL.cloud + 0.05, LOCAL.cloud + 0.4));
  const grey = mix(th.ink, WHITE, 0.55);
  const c = mix(th.accent, grey, E.move(prog(t, LOCAL.snip, LOCAL.snip + 0.3)));
  const cx = CLOUD.x + away * 120;
  const cy = CLOUD.y - away * 90;
  // the tether: a dashed curve; at the snip its two halves pull back toward their ends
  const a = {x: CLOUD.x - 96, y: CLOUD.y + 46};
  const b = TETHER_END;
  const mid = {x: (a.x + b.x) / 2 + 30, y: (a.y + b.y) / 2 - 40};
  const half = 0.5 * (1 - E.out(cut));
  const path = `M${a.x} ${a.y} Q${mid.x} ${mid.y} ${b.x} ${b.y}`;
  return (
    <svg width={1} height={1} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}>
      {/* the tether, in two halves after the cut */}
      <path d={path} pathLength={1} fill="none" stroke={css(mix(th.accent, th.ink, 0.15))} strokeWidth={9} strokeLinecap="round"
        strokeDasharray={t < LOCAL.snip ? `${draw} 1` : `${half} 1`} opacity={(1 - away) * clamp(inA * 2)} />
      {t >= LOCAL.snip ? (
        <path d={path} pathLength={1} fill="none" stroke={css(mix(th.accent, th.ink, 0.15))} strokeWidth={9} strokeLinecap="round"
          strokeDasharray={`0 ${1 - half} ${half} 0`} opacity={1 - E.in(prog(t, LOCAL.snip, LOCAL.snip + 0.4))} />
      ) : null}
      {/* the cloud */}
      <g transform={`translate(${cx} ${cy}) scale(${1.7 * (0.6 + 0.4 * inA) * (1 - 0.25 * away)}) translate(-70 -50)`} opacity={clamp(inA * 1.6) * (1 - away)}>
        <path d={cloudPath} fill="rgba(255,255,255,0.95)" stroke={css(c)} strokeWidth={6} strokeLinejoin="round" />
        {strike > 0.001 ? <line x1={22} y1={18} x2={22 + 96 * strike} y2={18 + 70 * strike} stroke={css(mix(th.ink, th.accent, 0.2))} strokeWidth={8} strokeLinecap="round" /> : null}
      </g>
    </svg>
  );
};
