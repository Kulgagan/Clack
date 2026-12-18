// Local.tsx (8.0-9.8 s, amber): the Wi-Fi drops out arc by arc and folds into an "Offline" pill; the
// buddy thinks and finishes anyway. Then the camera pulls back and everything we just saw was on a
// Mac's screen: it all runs right there. The pull-back is real geometry: the laptop is drawn around
// the full frame from the start, just outside it, so the camera can only find it by moving back.
import React from 'react';
import {AbsoluteFill} from 'remotion';
import {css, mix, Theme, WHITE} from '../lib/color';
import {clamp, E, lerp, prog, spring} from '../lib/ease';
import {SERIF} from '../lib/font';
import {C, H, LOCAL, PRIV, END, W} from '../timeline';

// the laptop's display in its final place on screen (16:9, like the frame)
export const DISPLAY = {cx: 960, cy: 452, w: 780};
export const S_FINAL = DISPLAY.w / W;

/** The pull-back: 0 = the frame is the display, 1 = the laptop sits in frame. */
export const pullAt = (t: number) => E.whip(prog(t, LOCAL.pull, LOCAL.pull + LOCAL.pullDur));
/** The end's push past the laptop: 0..1. */
export const pushAt = (t: number) => E.in(prog(t, END.launch + 0.04, END.launch + 0.38));

/** The stage transform: content (1920 x 1080 frame coords) to screen. */
export const stage = (t: number) => {
  const p = pullAt(t);
  const push = pushAt(t);
  const s = lerp(1, S_FINAL, p) * (1 + 2.2 * push);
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
  return {x: g.cx + (x - C.x) * g.s, y: g.cy + (y - C.y) * g.s, s: g.s};
};

const WIFI = {x: 960, y: 336};

const Wifi: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  const appear = spring(t - LOCAL.wifi, 0.36, 0.7);
  const col = css(mix(th.accent, th.ink, 0.12));
  const arcs = [3, 2, 1].map((n, i) => {
    const q = E.in(prog(t, LOCAL.drop[i], LOCAL.drop[i] + 0.17));
    return {n, q};
  });
  // the dot opens into the "Offline" pill
  const pill = spring(t - LOCAL.chip, 0.34, 0.74);
  const pw = lerp(30, 300, clamp(pill));
  const ph = lerp(30, 92, clamp(pill));
  return (
    <div
      style={{
        position: 'absolute',
        left: WIFI.x,
        top: WIFI.y,
        transform: `scale(${0.55 + 0.45 * appear})`,
        opacity: clamp(appear * 1.6),
        filter: appear < 0.6 ? `blur(${(0.6 - appear) * 20}px)` : undefined,
      }}
    >
      <svg width={1} height={1} style={{position: 'absolute', overflow: 'visible'}}>
        {arcs.map(({n, q}) => {
          const r = 36 + n * 46;
          const a0 = (-135 * Math.PI) / 180;
          const a1 = (-45 * Math.PI) / 180;
          return (
            <path
              key={n}
              d={`M${Math.cos(a0) * r} ${Math.sin(a0) * r + 40} A${r} ${r} 0 0 1 ${Math.cos(a1) * r} ${Math.sin(a1) * r + 40}`}
              fill="none"
              stroke={col}
              strokeWidth={24}
              strokeLinecap="round"
              opacity={1 - q}
              transform={`translate(0 ${q * 34})`}
              style={{filter: q > 0.02 ? `blur(${q * 10}px)` : undefined}}
            />
          );
        })}
      </svg>
      <div
        style={{
          position: 'absolute',
          left: -pw / 2,
          top: 40 - ph / 2,
          width: pw,
          height: ph,
          borderRadius: ph / 2,
          background: pill > 0.02 ? `linear-gradient(170deg, rgba(255,255,255,0.95), rgba(255,255,255,0.82))` : col,
          boxShadow: pill > 0.02 ? `0 18px 44px ${css(th.accent, 0.2)}, inset 0 0 0 2px ${css(th.accent, 0.12)}` : undefined,
          overflow: 'hidden',
        }}
      >
        {pill > 0.02 ? (
          <div
            style={{
              position: 'absolute',
              left: '50%',
              top: '50%',
              transform: `translate(-50%, -54%)`,
              display: 'flex',
              alignItems: 'center',
              gap: 16,
              whiteSpace: 'nowrap',
              fontFamily: SERIF,
              fontSize: 50,
              color: css(th.ink),
              opacity: clamp((pill - 0.35) * 2),
            }}
          >
            <span style={{width: 18, height: 18, borderRadius: 9, background: css(th.accent), display: 'inline-block'}} />
            Offline
          </div>
        ) : null}
      </div>
    </div>
  );
};

/** The reply bubble that says it got done anyway. */
const Done: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  const s = spring(t - LOCAL.done - 0.02, 0.36, 0.6);
  if (s < 0.005) return null;
  return (
    <div
      style={{
        position: 'absolute',
        left: 1110,
        top: 690,
        width: 112,
        height: 112,
        borderRadius: 56,
        background: `linear-gradient(155deg, ${css(mix(th.accent, WHITE, 0.25))}, ${css(th.accent)})`,
        boxShadow: `0 20px 50px ${css(th.accent, 0.3)}`,
        transform: `translate(-50%, -50%) scale(${s})`,
      }}
    >
      <svg viewBox="0 0 100 100" width={112} height={112}>
        <path
          d="M30 52 L45 66 L72 36"
          fill="none"
          stroke="#fff"
          strokeWidth={10}
          strokeLinecap="round"
          strokeLinejoin="round"
          pathLength={1}
          strokeDasharray={`${E.out(prog(t, LOCAL.done + 0.06, LOCAL.done + 0.26))} 1`}
        />
      </svg>
    </div>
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

/** The laptop and what's on its screen: the Local scene, then the stage for Private. */
export const MacStage: React.FC<{t: number; th: Theme}> = ({t, th}) => {
  if (t < LOCAL.in || t > END.launch + 0.45) return null;
  const g = stage(t);
  const fadeAway = 1 - E.in(prog(t, END.launch + 0.12, END.launch + 0.4));
  const bz = 15 / S_FINAL; // bezel, in frame units
  const rOuter = 24 / S_FINAL;
  const rInner = 12 / S_FINAL;
  const baseW = 1040 / S_FINAL;
  const baseH = 26 / S_FINAL;
  const showLaptop = g.p > 0.001;
  const dim = 1 - E.move(prog(t, PRIV.catch, PRIV.lock + 0.1)); // the screen's things step back for the lock
  return (
    <AbsoluteFill style={{opacity: fadeAway, filter: g.push > 0.02 || stageBlur(t) > 0.4 ? `blur(${(g.push * 10 + stageBlur(t)).toFixed(2)}px)` : undefined}}>
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          width: W,
          height: H,
          transformOrigin: '0 0',
          transform: `translate(${g.cx}px, ${g.cy}px) scale(${g.s}) translate(${-C.x}px, ${-C.y}px)`,
        }}
      >
        {showLaptop ? (
          <>
            {/* shadow under the laptop */}
            <div
              style={{
                position: 'absolute',
                left: C.x - baseW * 0.46,
                top: H + bz + baseH * 0.6,
                width: baseW * 0.92,
                height: 90 / S_FINAL,
                borderRadius: '50%',
                background: `radial-gradient(ellipse closest-side, ${css(mix(th.ink, th.accent, 0.3), 0.22)}, rgba(0,0,0,0))`,
              }}
            />
            {/* the base */}
            <div
              style={{
                position: 'absolute',
                left: C.x - baseW / 2,
                top: H + bz - 2,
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
                left: C.x - 80 / S_FINAL,
                top: H + bz - 2,
                width: 160 / S_FINAL,
                height: 8 / S_FINAL,
                borderRadius: `0 0 ${8 / S_FINAL}px ${8 / S_FINAL}px`,
                background: 'linear-gradient(180deg, #C4C7CF, #D8DAE0)',
              }}
            />
            {/* the bezel */}
            <div
              style={{
                position: 'absolute',
                left: -bz,
                top: -bz,
                width: W + 2 * bz,
                height: H + 2 * bz,
                borderRadius: rOuter,
                background: '#1C1C1F',
                boxShadow: `0 0 0 ${2 / S_FINAL}px #3A3A3E, 0 ${30 / S_FINAL}px ${80 / S_FINAL}px ${css(mix(th.ink, th.accent, 0.3), 0.18)}`,
              }}
            />
          </>
        ) : null}
        {/* the display */}
        <div
          style={{
            position: 'absolute',
            left: 0,
            top: 0,
            width: W,
            height: H,
            overflow: 'hidden',
            borderRadius: showLaptop ? rInner * g.p : 0,
          }}
        >
          {t >= LOCAL.pull - 0.02 ? <Ground th={th} /> : null}
          <div style={{position: 'absolute', inset: 0, opacity: dim}}>
            <Wifi t={t} th={th} />
            <Done t={t} th={th} />
          </div>
          {showLaptop ? (
            <div
              style={{
                position: 'absolute',
                left: C.x - 70 / S_FINAL,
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
