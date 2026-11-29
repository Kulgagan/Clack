// Hook.tsx: scene 1. One line on the problem, resolving word by word from frame 3.
import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {useFormat} from '../brand';
import {Lines, type VisualLine} from '../components/Words';
import {HOOK} from '../timeline';

const WIDE: VisualLine[] = [
  {text: 'Screen assistants live in the cloud.', start: HOOK.line1Start},
  {text: 'And bill you every month.', start: HOOK.line2Start},
];

const TALL: VisualLine[] = [
  {text: 'Screen assistants', start: HOOK.line1Start},
  {text: 'live in the cloud.', start: HOOK.line1Start, firstIndex: 2},
  {text: 'And bill you', start: HOOK.line2Start},
  {text: 'every month.', start: HOOK.line2Start, firstIndex: 3},
];

export const Hook: React.FC = () => {
  const frame = useCurrentFrame();
  const tall = useFormat() === 'tall';
  return (
    <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
      <div
        style={{
          // a slow push-in on the type for the whole scene
          scale: String(interpolate(frame, [0, HOOK.driftEnd], [1, 1.035])),
        }}
      >
        <Lines
          lines={tall ? TALL : WIDE}
          fontSize={tall ? 112 : 108}
          lineHeight={tall ? 1.12 : 1.16}
          stagger={HOOK.wordStagger}
          inFrames={HOOK.wordIn}
          exitAt={HOOK.exitStart}
          exitFrames={HOOK.exitDuration}
        />
      </div>
    </AbsoluteFill>
  );
};
