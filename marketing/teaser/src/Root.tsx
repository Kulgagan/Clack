// Root.tsx: the teaser at three frame rates. All motion is a function of time in seconds, so they are
// the same film: "Teaser" (60 fps) to preview, "Teaser240" (240 fps) for the master, whose every four
// frames are averaged into one 60 fps frame (true motion blur, see render.sh).
import React from 'react';
import {Composition} from 'remotion';
import {Film} from './Film';
import {FILM, H, W} from './timeline';

export const RemotionRoot: React.FC = () => (
  <>
    <Composition id="Teaser" component={Film} durationInFrames={Math.round(FILM * 60)} fps={60} width={W} height={H} />
    <Composition id="Teaser30" component={Film} durationInFrames={Math.round(FILM * 30)} fps={30} width={W} height={H} />
    <Composition id="Teaser240" component={Film} durationInFrames={Math.round(FILM * 240)} fps={240} width={W} height={H} />
  </>
);
