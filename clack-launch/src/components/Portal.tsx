// Portal.tsx: the halo wipe. The logo's halo lifts off, turns to face the viewer and opens; the
// next scene shows through it. It starts exactly on the real halo (the scene before hides its PNG
// halo on the same frame), so the hand-off is invisible.
import React from 'react';
import {AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';
import {ellipsePath, HaloRing, type RingGeom} from './Logo';

const grow = Easing.bezier(0.6, 0, 0.3, 1); // slow lift, then it opens fast
const turn = Easing.bezier(0.3, 0, 0.2, 1);

/** The ring's shape `t` (0..1) of the way through the wipe. */
export const portalGeom = (start: RingGeom, t: number, width: number, height: number): RingGeom => {
  const corners = [
    [0, 0],
    [width, 0],
    [0, height],
    [width, height],
  ];
  const cover =
    Math.max(...corners.map(([x, y]) => Math.hypot(x - start.cx, y - start.cy))) * 1.04 + start.stroke * 3;
  const g = grow(t);
  const k = turn(Math.min(1, t / 0.7));
  const a0 = start.ry / start.rx;
  const rx = start.rx * Math.pow(cover / start.rx, g);
  return {
    cx: start.cx,
    cy: start.cy,
    rx,
    ry: rx * (a0 + (1 - a0) * k),
    angle: start.angle * (1 - k),
    stroke: start.stroke * (1 + 1.4 * g),
  };
};

export const Portal: React.FC<{
  readonly start: RingGeom; // the halo on screen in the outgoing scene
  readonly duration: number;
  readonly children: React.ReactNode; // the incoming scene, with its own paper
}> = ({start, duration, children}) => {
  const frame = useCurrentFrame();
  const {width, height} = useVideoConfig();
  const t = Math.max(0, Math.min(1, frame / duration));
  const open = frame >= duration;
  const g = portalGeom(start, t, width, height);
  return (
    <AbsoluteFill>
      <AbsoluteFill
        style={{
          clipPath: open ? undefined : `path('${ellipsePath(g.cx, g.cy, g.rx, g.ry, g.angle)}')`,
        }}
      >
        {children}
      </AbsoluteFill>
      {open ? null : (
        <HaloRing
          g={g}
          width={width}
          height={height}
          opacity={interpolate(t, [0.7, 1], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}
        />
      )}
    </AbsoluteFill>
  );
};
