// Proof.tsx: scene 4. Three short claims, each true in the README, stacked as a list. The halo cursor
// leaves the halo that opened this scene, glides to each line, presses, and the line resolves.
import React from 'react';
import {AbsoluteFill, Easing, interpolate, useCurrentFrame} from 'remotion';
import {useFormat} from '../brand';
import {HaloCursor} from '../components/HaloCursor';
import {HALO, TIP} from '../components/Logo';
import {Paper} from '../components/Paper';
import {Lines, type VisualLine} from '../components/Words';
import {demoHalo, proofLayout} from '../layout';
import {glide, PICK, press} from '../motion';
import {PROOF, SCENES} from '../timeline';

const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;

// README: "Every model runs on your Mac." / free, no account or subscription / "works with Wi-Fi off"
const WIDE = [['Every model runs on your Mac.'], ['$0. No account, no subscription.'], ['Works with the Wi-Fi off.']];
const TALL = [
  ['Every model runs', 'on your Mac.'],
  ['$0. No account,', 'no subscription.'],
  ['Works with the', 'Wi-Fi off.'],
];

export const Proof: React.FC = () => {
  const frame = useCurrentFrame();
  const format = useFormat();
  const wide = format === 'wide';
  const L = proofLayout(format);
  const [b0, b1, b2] = PROOF.beats;

  // the cursor starts where the portal's halo was, so this halo is the one that opened the scene
  const portal = demoHalo(format);
  const entry = {x: portal.cx - (HALO.cx - TIP.x) * L.s, y: portal.cy - (HALO.cy - TIP.y) * L.s};
  const g =
    frame < b1 - PROOF.glide
      ? glide(frame, b0 - PROOF.firstGlide, PROOF.firstGlide, entry, L.tips[0], PICK.spring)
      : frame < b2 - PROOF.glide
        ? glide(frame, b1 - PROOF.glide, PROOF.glide, L.tips[0], L.tips[1], PICK.spring)
        : glide(frame, b2 - PROOF.glide, PROOF.glide, L.tips[1], L.tips[2], PICK.spring);
  const pressed = Math.max(...PROOF.beats.map((b) => press(frame, b)));

  // while the next halo opens, this scene sinks back a little
  const sink = interpolate(frame, [PROOF.portalOut, SCENES.proof.duration], [0, 1], {
    ...clamp,
    easing: Easing.bezier(0.4, 0, 0.6, 1),
  });

  const lineHeight = wide ? 1.16 : 1.08;
  const lines = wide ? WIDE : TALL;
  return (
    <AbsoluteFill>
      <Paper />
      <AbsoluteFill style={{scale: String(1 - 0.035 * sink), filter: sink > 0.01 ? `blur(${3 * sink}px)` : undefined}}>
        {lines.map((rows, i) => {
          const beat = PROOF.beats[i];
          const next = PROOF.beats[i + 1];
          const dim =
            next === undefined
              ? 0
              : interpolate(frame, [next - PROOF.lineOut, next - PROOF.lineOut + 10], [0, 1], clamp);
          const h = rows.length * L.fontSize * lineHeight;
          let index = 0;
          const visual: VisualLine[] = rows.map((text) => {
            const v = {text, start: beat + PROOF.lineDelay, firstIndex: index};
            index += text.split(' ').length;
            return v;
          });
          return (
            <div
              key={rows[0]}
              style={{position: 'absolute', left: L.textX, top: L.centres[i] - h / 2, opacity: 1 - 0.62 * dim}}
            >
              <Lines
                lines={visual}
                fontSize={L.fontSize}
                lineHeight={lineHeight}
                stagger={PROOF.wordStagger}
                inFrames={PROOF.wordIn}
                align="left"
              />
            </div>
          );
        })}
        <HaloCursor
          x={g.x}
          y={g.y}
          scale={L.s}
          tilt={g.tilt}
          pressed={pressed}
          pulse={PICK.pulse}
          pulseAt={PROOF.beats}
          haloOpacity={frame >= PROOF.portalOut ? 0 : 1}
        />
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
