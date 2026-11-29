import React from 'react';
import {AbsoluteFill, Img, staticFile, useVideoConfig} from 'remotion';
import {PAPER} from '../brand';

/** Warm beige paper with a very soft gradient. Every scene sits on its own sheet. */
export const Paper: React.FC<{readonly children?: React.ReactNode}> = ({children}) => (
  <AbsoluteFill
    style={{
      backgroundColor: PAPER,
      backgroundImage:
        'radial-gradient(130% 95% at 50% 36%, #F6F2EA 0%, #F4EFE6 38%, #EFE8DC 78%, #EAE2D4 100%)',
    }}
  >
    {children}
  </AbsoluteFill>
);

/** Fine paper grain over the whole frame (neutral grey noise, soft-light, so it adds no colour). */
export const Grain: React.FC = () => {
  const {width, height} = useVideoConfig();
  const tiles = [];
  for (let y = 0; y < height; y += TILE) {
    for (let x = 0; x < width; x += TILE) {
      tiles.push(
        <Img
          key={`${x}-${y}`}
          src={staticFile('textures/paper-grain.png')}
          style={{position: 'absolute', left: x, top: y, width: TILE, height: TILE}}
        />,
      );
    }
  }
  return (
    <AbsoluteFill style={{mixBlendMode: 'soft-light', opacity: 0.55, pointerEvents: 'none'}}>
      {tiles}
    </AbsoluteFill>
  );
};

const TILE = 512;
