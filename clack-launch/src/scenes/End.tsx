// End.tsx: scene 5. Restages assets/clack-logo-animation.mp4: the wordmark first, then the haloed cursor
// glides in and clacks into the lockup, knocking the wordmark into place. Tagline, link, a long hold.
import React from 'react';
import {AbsoluteFill, Easing, interpolate, spring, useCurrentFrame} from 'remotion';
import {INK_2, SERIF, useFormat} from '../brand';
import {HaloCursor} from '../components/HaloCursor';
import {LockupSpace, LogoPart} from '../components/Logo';
import {Paper} from '../components/Paper';
import {Lines} from '../components/Words';
import {endLayout} from '../layout';
import {CURSOR_SPRINGS, glide, PICK, press} from '../motion';
import {END, FPS} from '../timeline';

const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;
const ease = Easing.bezier(0.16, 1, 0.3, 1);

const GLIDE = 26; // frames of the cursor's spring into the lockup
// the first frame the spring reaches the lockup: the moment of the clack
const IMPACT = (() => {
  for (let f = 0; f <= GLIDE; f++) {
    if (spring({frame: f, fps: FPS, config: CURSOR_SPRINGS[PICK.spring], durationInFrames: GLIDE}) >= 0.999) return f;
  }
  return GLIDE;
})();

export const End: React.FC = () => {
  const frame = useCurrentFrame();
  const format = useFormat();
  const L = endLayout(format);

  // the cursor waits where the portal opened, then glides in so it lands exactly on END.clack
  const start = END.clack - IMPACT;
  const g = glide(frame, start, GLIDE, L.entry, L.rest, PICK.spring, -1);
  const s = L.entryScale + (L.scale - L.entryScale) * Math.min(1, Math.max(0, g.k));
  // its halo opened the portal; it re-forms once the ring has gone
  const halo = interpolate(frame, [18, 30], [0, 1], clamp);

  // the wordmark: resolves first, a little left; the cursor's arrival knocks it home
  const w = interpolate(frame, [END.wordIn, END.wordIn + END.wordInFrames], [0, 1], {...clamp, easing: ease});
  const push = Math.max(-L.wordPush, g.x - L.rest.x);

  const link = interpolate(frame, [END.linkIn, END.linkIn + 12], [0, 1], {...clamp, easing: ease});

  return (
    <AbsoluteFill>
      <Paper />
      <LockupSpace x={L.rest.x} y={L.rest.y} scale={L.scale}>
        <LogoPart
          part="word"
          scale={L.scale}
          style={{
            opacity: Math.min(1, w * 1.5),
            filter: w < 0.995 ? `blur(${(1 - w) * 12}px)` : undefined,
            translate: `${push}px 0px`,
          }}
        />
      </LockupSpace>
      <HaloCursor
        x={g.x}
        y={g.y}
        scale={s}
        tilt={g.tilt}
        pressed={press(frame, END.clack)}
        pulse={PICK.pulse}
        pulseAt={[END.clack + 1]}
        haloOpacity={halo}
      />
      <div style={{position: 'absolute', left: 0, right: 0, top: L.tagline.y - L.tagline.fontSize * 0.62}}>
        <Lines
          lines={[{text: 'Your cursor just got a buddy.', start: END.taglineIn}]}
          fontSize={L.tagline.fontSize}
          stagger={3}
          inFrames={10}
        />
      </div>
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          top: L.link.y - L.link.fontSize * 0.62,
          textAlign: 'center',
          fontFamily: SERIF,
          fontSize: L.link.fontSize,
          letterSpacing: '0.01em',
          color: INK_2,
          opacity: link,
          filter: link < 0.995 ? `blur(${(1 - link) * 8}px)` : undefined,
        }}
      >
        github.com/Kulgagan/Clack
      </div>
    </AbsoluteFill>
  );
};
