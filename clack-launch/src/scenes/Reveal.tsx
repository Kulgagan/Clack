// Reveal.tsx: scene 2. The halo cursor glides in, its halo pulses, the wordmark resolves beside it.
// From REVEAL.holdUntil the PNG halo hands over to the portal ring, which opens into the demo.
import React from 'react';
import {AbsoluteFill, Easing, interpolate, useCurrentFrame} from 'remotion';
import {useFormat} from '../brand';
import {HaloCursor} from '../components/HaloCursor';
import {LockupSpace, LogoPart} from '../components/Logo';
import {revealLayout} from '../layout';
import {glide, PICK} from '../motion';
import {REVEAL, SCENES} from '../timeline';

const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;

export const Reveal: React.FC = () => {
  const frame = useCurrentFrame();
  const {scale, rest, from} = revealLayout(useFormat());
  const g = glide(frame, REVEAL.glideStart, REVEAL.glideFrames, from, rest, PICK.spring, -1);

  // the wordmark: blur 12 px -> sharp, a breath of scale, no slide
  const w = interpolate(frame, [REVEAL.wordStart, REVEAL.wordStart + REVEAL.wordIn], [0, 1], {
    ...clamp,
    easing: Easing.bezier(0.16, 1, 0.3, 1),
  });

  // once the halo opens, the rest of the lockup sinks back a little as the demo comes through
  const sink = interpolate(frame, [REVEAL.holdUntil, SCENES.reveal.duration], [0, 1], {
    ...clamp,
    easing: Easing.bezier(0.4, 0, 0.6, 1),
  });

  return (
    <AbsoluteFill
      style={{
        scale: String(1 - 0.035 * sink),
        filter: sink > 0.01 ? `blur(${3 * sink}px)` : undefined,
      }}
    >
      <LockupSpace x={rest.x} y={rest.y} scale={scale}>
        <LogoPart
          part="word"
          scale={scale}
          style={{
            opacity: Math.min(1, w * 1.5),
            filter: w < 0.995 ? `blur(${(1 - w) * 12}px)` : undefined,
            scale: String(1.02 - 0.02 * w),
          }}
        />
      </LockupSpace>
      <HaloCursor
        x={g.x}
        y={g.y}
        scale={scale}
        tilt={g.tilt}
        pulse={PICK.pulse}
        pulseAt={[REVEAL.pulse]}
        haloOpacity={frame >= REVEAL.holdUntil ? 0 : 1}
      />
    </AbsoluteFill>
  );
};
