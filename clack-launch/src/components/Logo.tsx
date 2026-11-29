// Logo.tsx: the Clack logo, cut from the owner's own lockup (assets/Logo with wordmark@2x.png).
// Nothing is redrawn: each part is a crop window onto public/assets/derived/lockup-alpha.png, which is
// that PNG with its beige backdrop made transparent (composited over #F4EFE6 it is identical to the
// original within 0.7/255). Halo, arrow and wordmark are separate crops so they can move on their own;
// at rest they reassemble the lockup exactly.
import React from 'react';
import {Img, staticFile} from 'remotion';
import {INK} from '../brand';

export const LOCKUP_SRC = 'assets/derived/lockup-alpha.png';
export const LOCKUP_W = 2400;
export const LOCKUP_H = 1200;

type Box = {readonly x: number; readonly y: number; readonly w: number; readonly h: number};

// Crop windows in source pixels (measured from the PNG's ink).
export const PARTS: Record<'halo' | 'arrow' | 'word', Box> = {
  halo: {x: 392, y: 344, w: 222, h: 136}, // ink 402–603 × 354–468
  arrow: {x: 523, y: 484, w: 245, h: 372}, // ink 533–758 × 494–845
  word: {x: 871, y: 504, w: 1136, h: 354}, // ink 881–1997 × 514–847
};

// The halo as an ellipse (centre line of its stroke), fitted to the PNG's pixels.
export const HALO = {cx: 502.8, cy: 410.92, rx: 96.5, ry: 30.75, angle: -22.43, stroke: 20.3};
// The arrow's tip.
export const TIP = {x: 539.5, y: 494};
// Ink bounding boxes.
export const CURSOR_BOX: Box = {x: 402, y: 354, w: 356, h: 491};
export const LOCKUP_BOX: Box = {x: 402, y: 354, w: 1595, h: 493};

/** One part of the logo, positioned in lockup space (origin = the PNG's top-left, times `scale`). */
export const LogoPart: React.FC<{
  readonly part: keyof typeof PARTS;
  readonly scale: number;
  readonly style?: React.CSSProperties;
}> = ({part, scale, style}) => {
  const p = PARTS[part];
  // turn and scale around the part's own anchor: the halo's centre, the arrow's tip
  const origin =
    part === 'halo'
      ? `${(HALO.cx - p.x) * scale}px ${(HALO.cy - p.y) * scale}px`
      : part === 'arrow'
        ? `${(TIP.x - p.x) * scale}px ${(TIP.y - p.y) * scale}px`
        : '0px 50%';
  return (
    <div
      style={{
        position: 'absolute',
        left: p.x * scale,
        top: p.y * scale,
        width: p.w * scale,
        height: p.h * scale,
        overflow: 'hidden',
        transformOrigin: origin,
        ...style,
      }}
    >
      <Img
        src={staticFile(LOCKUP_SRC)}
        style={{
          position: 'absolute',
          left: -p.x * scale,
          top: -p.y * scale,
          width: LOCKUP_W * scale,
          height: LOCKUP_H * scale,
          maxWidth: 'none',
        }}
      />
    </div>
  );
};

/**
 * Lockup space: a zero-size box whose origin is where the PNG's top-left would be.
 * `x`, `y` place a chosen anchor of the lockup on screen.
 */
export const LockupSpace: React.FC<{
  readonly x: number;
  readonly y: number;
  readonly scale: number;
  readonly anchor?: {x: number; y: number}; // in source px; default = the tip of the arrow
  readonly style?: React.CSSProperties;
  readonly children: React.ReactNode;
}> = ({x, y, scale, anchor = TIP, style, children}) => (
  <div
    style={{
      position: 'absolute',
      left: x - anchor.x * scale,
      top: y - anchor.y * scale,
      width: 0,
      height: 0,
      ...style,
    }}
  >
    {children}
  </div>
);

/** An SVG path for a rotated ellipse, usable as a CSS clip-path. */
export const ellipsePath = (cx: number, cy: number, rx: number, ry: number, angleDeg: number) => {
  const a = (angleDeg * Math.PI) / 180;
  const ux = Math.cos(a) * rx;
  const uy = Math.sin(a) * rx;
  const p1 = `${cx + ux} ${cy + uy}`;
  const p2 = `${cx - ux} ${cy - uy}`;
  return `M ${p1} A ${rx} ${ry} ${angleDeg} 1 0 ${p2} A ${rx} ${ry} ${angleDeg} 1 0 ${p1} Z`;
};

export type RingGeom = {cx: number; cy: number; rx: number; ry: number; angle: number; stroke: number};

/** The halo's geometry on screen for a lockup placed with LockupSpace(x, y, scale, anchor). */
export const haloOnScreen = (
  x: number,
  y: number,
  scale: number,
  anchor: {x: number; y: number} = TIP,
): RingGeom => ({
  cx: x + (HALO.cx - anchor.x) * scale,
  cy: y + (HALO.cy - anchor.y) * scale,
  rx: HALO.rx * scale,
  ry: HALO.ry * scale,
  angle: HALO.angle,
  stroke: HALO.stroke * scale,
});

/**
 * A ring in the halo's exact shape, drawn as a vector. Used only for motion the PNG can't do
 * cleanly (echoes and the portal opening); it always starts exactly on top of the real halo.
 */
export const HaloRing: React.FC<{
  readonly g: RingGeom;
  readonly opacity?: number;
  readonly width: number;
  readonly height: number;
}> = ({g, opacity = 1, width, height}) => (
  <svg
    width={width}
    height={height}
    style={{position: 'absolute', left: 0, top: 0, overflow: 'visible', pointerEvents: 'none'}}
  >
    <ellipse
      cx={g.cx}
      cy={g.cy}
      rx={g.rx}
      ry={g.ry}
      transform={`rotate(${g.angle} ${g.cx} ${g.cy})`}
      fill="none"
      stroke={INK}
      strokeWidth={g.stroke}
      opacity={opacity}
    />
  </svg>
);
