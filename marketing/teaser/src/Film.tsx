// Film.tsx: the whole teaser as one continuous shot. Layers, back to front: the ground (tints bloom
// from scene to scene), the world the camera travels through (Hook, Act, Free), the captions, the Mac
// (Offline on its screen, Local, Private), the logo (End), and the buddy on top of everything, always.
// Around all of it: the impact frames (a negative and a positive flash, a shake and a zoom punch on the
// big hits). The last 0.3 s turn back into the first frame so the Reel loops without a seam.
import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig} from 'remotion';
import {buddyAt, poseAt, Themes} from './choreo';
import {by} from './format';
import {css, INK, mix, PAPER_THEME, theme, TINT} from './lib/color';
import {E, prog} from './lib/ease';
import './lib/font';
import {Backdrop, Wash} from './parts/Backdrop';
import {Buddy} from './parts/Buddy';
import {FocusLines, impactAt, impactFilter, ImpactTint, impactTransform} from './parts/Impact';
import {Letters} from './parts/Letters';
import {Act} from './scenes/Act';
import {End, LOCKUP_C, TIP_END} from './scenes/End';
import {diveAt, Free, ZERO_C, ZERO_HOLE, ZERO_OFF, ZERO_PATH, ZERO_PX, zoomAt} from './scenes/Free';
import {Hook} from './scenes/Hook';
import {CloudCut, DISPLAY, MacStage, offPt, toScreen, WIFI_TOGGLE} from './scenes/Local';
import {LOCK, Private} from './scenes/Private';
import {ACT, C, camAt, END, FILM, FOCUS_Y, FREE, H, HOOK, LOCAL, LOOP, OFF, PRIV, W} from './timeline';

export const TH: Themes = {
  sky: theme('sky'),
  iris: theme('iris'),
  rose: theme('rose'),
  amber: theme('amber'),
  mint: theme('mint'),
  lime: theme('lime'),
  paper: PAPER_THEME,
};

const ZERO_SCREEN = {x: C.x + ZERO_OFF.x, y: FOCUS_Y + ZERO_OFF.y};
// the amber shows through the 0's hole as the camera flies into it, its edge kept under the stroke
const holeAt = (t: number) => {
  const s = (ZERO_PX / 1000) * zoomAt(t);
  return {rx: (ZERO_HOLE.rx + 85) * s, ry: (ZERO_HOLE.ry + 34.5) * s};
};

const WASHES: Wash[] = [
  {at: HOOK.out + 0.02, dur: 0.52, theme: TH.iris, ...by({x: W + 260, y: 1000}, {x: 2160, y: 560})},
  {at: ACT.out + 0.04, dur: 0.5, theme: TH.rose, ...by({x: 540, y: H + 200}, {x: 960, y: 1260})},
  {at: FREE.out, dur: 0.42, theme: TH.amber, x: ZERO_SCREEN.x, y: ZERO_SCREEN.y, ellipse: holeAt},
  {at: LOCAL.pull + 0.06, dur: 0.66, theme: TH.mint, x: DISPLAY.cx, y: DISPLAY.cy},
  {at: PRIV.wash, dur: 0.6, theme: TH.lime, x: DISPLAY.cx, y: DISPLAY.cy},
  {at: END.launch + 0.04, dur: 0.52, theme: TH.paper, x: DISPLAY.cx, y: DISPLAY.cy + 30},
  // the loop: the sky rises from below as the end card leaves, back to the first frame
  {at: END.loop, dur: LOOP, theme: TH.sky, x: C.x, y: H + 300},
];

/** Each hit flashes in its scene's colour, deepened so white forms read on it. The logo, the biggest hit,
 * gets plain ink. */
const IMPACT_INK: Record<string, string> = {
  halo: css(mix(TINT.sky, INK, 0.42)),
  zero: css(mix(TINT.rose, INK, 0.4)),
  wifi: css(mix(TINT.ember, INK, 0.38)),
  lock: css(mix(TINT.lime, INK, 0.5)),
  logo: css(INK),
  triad: css(INK),
};

/** Where each impact points: the thing that was hit. */
const impactPoint = (at: string | null, t: number) => {
  switch (at) {
    case 'halo': {
      const p = poseAt(t);
      return {x: p.x + 8.5 * p.k, y: p.y + 2 * p.k};
    }
    case 'zero':
      return ZERO_SCREEN;
    case 'wifi': {
      const q = offPt(WIFI_TOGGLE.x, WIFI_TOGGLE.y);
      const s = toScreen(t, q.x, q.y);
      return {x: s.x, y: s.y};
    }
    case 'lock':
      return {x: LOCK.x, y: LOCK.y - 20};
    case 'logo':
      return {x: TIP_END.x + 60, y: TIP_END.y + 100};
    case 'triad':
      return {x: LOCKUP_C.x + by(262, 240), y: by(1124, 748)};
    default:
      return C;
  }
};

export const Film: React.FC = () => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame / fps;
  const cam = camAt(t);
  const dive = diveAt(t);
  const z = zoomAt(t);
  // motion blur between sub-frames: half the distance travelled in one 1/240 s step
  const h = 1 / 960;
  const c0 = camAt(t - h);
  const c1 = camAt(t + h);
  const sx = (Math.abs(c1.x - c0.x) / (2 * h) / 240) * 0.5;
  const sy = (Math.abs(c1.y - c0.y) / (2 * h) / 240) * 0.5;
  const worldBlur = sx > 0.4 || sy > 0.4;
  const zRate = (Math.log(zoomAt(t + h)) - Math.log(zoomAt(t - h))) / (2 * h);
  const zBlurPx = (zRate / 240) * Math.min(0.33 * ZERO_PX * z, 1000) * 0.5;

  const imp = impactAt(t);
  const ip = impactPoint(imp.at, t);
  // the loop: the end card leaves, the first scene arrives (at its own time before zero)
  const loopT = t - FILM;
  const looping = t > END.loop;
  const leave = E.out(prog(t, END.loop, END.loop + 0.17));

  return (
    <AbsoluteFill style={{background: '#fff', overflow: 'hidden'}}>
      <AbsoluteFill style={{transform: impactTransform(imp, ip.x, ip.y), filter: impactFilter(imp.mode)}}>
        <Backdrop t={t} base={TH.sky} washes={WASHES} />
        <svg width={0} height={0} style={{position: 'absolute'}}>
          <defs>
            <filter id="worldBlur" x="-12%" y="-12%" width="124%" height="124%" colorInterpolationFilters="sRGB">
              <feGaussianBlur stdDeviation={`${sx.toFixed(2)} ${sy.toFixed(2)}`} />
            </filter>
            <filter id="zeroBlur" filterUnits="userSpaceOnUse" x={-400} y={-500} width={1300} height={1700}>
              <feGaussianBlur stdDeviation={Math.max(0, zBlurPx / ((ZERO_PX / 1000) * z)).toFixed(2)} />
            </filter>
          </defs>
        </svg>
        {t < FREE.out + 0.5 ? (
          <div style={{position: 'absolute', inset: 0, filter: worldBlur ? 'url(#worldBlur)' : undefined}}>
            <div style={{position: 'absolute', inset: 0, transform: `translate(${-cam.x}px, ${-cam.y}px)`}}>
              <div style={{position: 'absolute', inset: 0, opacity: 1 - E.in(prog(t, FREE.out + 0.3, FREE.out + 0.42))}}>
                <Hook t={t} th={TH.sky} camX={cam.x} />
                <Act t={t} th={[TH.sky, TH.iris]} />
                <Free t={t} th={TH.rose} />
              </div>
            </div>
          </div>
        ) : null}
        {dive > 0 && dive < 1 ? (
          <svg width={1} height={1} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}>
            <path
              d={ZERO_PATH}
              fill={css(mix(TH.rose.accent, TH.rose.ink, 0.12))}
              filter={zBlurPx > 0.4 ? 'url(#zeroBlur)' : undefined}
              transform={`translate(${ZERO_SCREEN.x} ${ZERO_SCREEN.y}) scale(${(ZERO_PX / 1000) * z} ${(-ZERO_PX / 1000) * z}) translate(${-ZERO_C.x} ${-ZERO_C.y})`}
            />
          </svg>
        ) : null}
        {t > ACT.caption - 0.05 && t < ACT.out + 0.3 ? (
          <Letters
            text="Just ask Clack."
            by="word"
            t={t}
            at={ACT.caption}
            x={C.x}
            y={by(590, 232)}
            size={by(112, 92)}
            color={TH.iris.ink}
            alpha={0.92}
            stagger={0.09}
            dur={0.6}
            blur={18}
            rise={0.4}
            out={ACT.captionOut}
            outDur={0.24}
            outStagger={0.04}
            outDy={-70}
            outBlur={20}
          />
        ) : null}
        <MacStage t={t} th={TH.amber} />
        <CloudCut t={t} th={TH.mint} />
        <Private t={t} th={TH.lime} />
        {t > LOCAL.caption - 0.05 && t < LOCAL.captionOut + 0.4 ? (
          <Letters text="Runs on your Mac." by="word" t={t} at={LOCAL.caption} x={C.x} y={by(1290, 852)} size={by(76, 84)} color={TH.mint.ink} alpha={0.92}
            stagger={0.09} dur={0.65} blur={18} rise={0.4} out={LOCAL.captionOut} outDur={0.26} outStagger={0.03} outDy={-40} outBlur={18} />
        ) : null}
        {t > PRIV.caption - 0.05 && t < END.launch + 0.1 ? (
          <Letters text="Nothing leaves your Mac." by="word" t={t} at={PRIV.caption} x={C.x} y={by(1290, 852)} size={by(76, 84)} color={TH.lime.ink} alpha={0.92}
            stagger={0.08} dur={0.65} blur={18} rise={0.4} out={END.launch - 0.16} outDur={0.24} outStagger={0.02} outDy={-40} outBlur={18} />
        ) : null}
        <div
          style={{
            position: 'absolute',
            inset: 0,
            opacity: 1 - leave,
            transform: looping ? `translateY(${-leave * 90}px) scale(${1 + 0.14 * leave})` : undefined,
            transformOrigin: `${C.x}px ${FOCUS_Y}px`,
            filter: looping ? `blur(${(leave * 30).toFixed(2)}px)` : undefined,
          }}
        >
          <End t={t} />
          <Buddy {...buddyAt(t, TH)} />
        </div>
        {looping ? (
          <>
            <Hook t={loopT} th={TH.sky} camX={0} />
            <Buddy {...buddyAt(loopT, TH)} />
          </>
        ) : null}
      </AbsoluteFill>
      <ImpactTint st={imp} ink={IMPACT_INK[imp.at ?? 'logo']} />
      <FocusLines st={imp} x={ip.x} y={ip.y} ink={IMPACT_INK[imp.at ?? 'logo']} />
    </AbsoluteFill>
  );
};

export const FILM_TIMES = {OFF, PRIV};
