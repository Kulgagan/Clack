// Film.tsx: the whole teaser as one continuous shot. Layers, back to front: the ground (tints bloom
// from scene to scene), the world the camera travels through (Hook, Act, Free), the captions, the Mac
// (Offline on its screen, Local, Private), the logo (End), and the buddy on top of everything, always.
import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig} from 'remotion';
import {buddyAt, Themes} from './choreo';
import {PAPER_THEME, theme} from './lib/color';
import {E, prog} from './lib/ease';
import './lib/font';
import {Backdrop, Wash} from './parts/Backdrop';
import {Buddy} from './parts/Buddy';
import {Letters} from './parts/Letters';
import {Act} from './scenes/Act';
import {End} from './scenes/End';
import {css, mix} from './lib/color';
import {diveAt, Free, ZERO_C, ZERO_HOLE, ZERO_OFF, ZERO_PATH, ZERO_PX, zoomAt} from './scenes/Free';
import {Hook} from './scenes/Hook';
import {CloudCut, MacStage} from './scenes/Local';
import {Private} from './scenes/Private';
import {ACT, camAt, END, FREE, HOOK, LOCAL, OFF, PRIV} from './timeline';

export const TH: Themes = {
  sky: theme('sky'),
  iris: theme('iris'),
  rose: theme('rose'),
  amber: theme('amber'),
  mint: theme('mint'),
  lime: theme('lime'),
  paper: PAPER_THEME,
};

const ZERO_SCREEN = {x: 960 + ZERO_OFF.x, y: 540 + ZERO_OFF.y};
// the amber shows through the 0's hole as the camera flies into it, its edge kept under the stroke
const holeAt = (t: number) => {
  const s = (ZERO_PX / 1000) * zoomAt(t);
  return {rx: (ZERO_HOLE.rx + 85) * s, ry: (ZERO_HOLE.ry + 34.5) * s};
};

const WASHES: Wash[] = [
  {at: HOOK.out + 0.02, dur: 0.52, theme: TH.iris, x: 2160, y: 560},
  {at: ACT.out + 0.04, dur: 0.5, theme: TH.rose, x: 960, y: 1260},
  {at: FREE.out, dur: 0.42, theme: TH.amber, x: 960 + ZERO_OFF.x, y: 540 + ZERO_OFF.y, ellipse: holeAt},
  {at: LOCAL.pull + 0.06, dur: 0.66, theme: TH.mint, x: 960, y: 440},
  {at: PRIV.wash, dur: 0.6, theme: TH.lime, x: 960, y: 420},
  {at: END.launch + 0.04, dur: 0.52, theme: TH.paper, x: 960, y: 456},
];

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
  return (
    <AbsoluteFill style={{background: '#fff', overflow: 'hidden'}}>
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
          text="Just ask."
          by="word"
          t={t}
          at={ACT.caption}
          x={960}
          y={232}
          size={92}
          color={TH.iris.ink}
          alpha={0.92}
          stagger={0.1}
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
        <Letters text="Runs on your Mac." by="word" t={t} at={LOCAL.caption} x={960} y={852} size={84} color={TH.mint.ink} alpha={0.92}
          stagger={0.09} dur={0.65} blur={18} rise={0.4} out={LOCAL.captionOut} outDur={0.26} outStagger={0.03} outDy={-40} outBlur={18} />
      ) : null}
      {t > PRIV.caption - 0.05 && t < END.launch + 0.1 ? (
        <Letters text="Nothing leaves your Mac." by="word" t={t} at={PRIV.caption} x={960} y={852} size={84} color={TH.lime.ink} alpha={0.92}
          stagger={0.08} dur={0.65} blur={18} rise={0.4} out={END.launch - 0.16} outDur={0.24} outStagger={0.02} outDy={-40} outBlur={18} />
      ) : null}
      <End t={t} />
      <Buddy {...buddyAt(t, TH)} />
    </AbsoluteFill>
  );
};

export const FILM_TIMES = {OFF, PRIV};
