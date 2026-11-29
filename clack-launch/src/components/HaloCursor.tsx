// HaloCursor.tsx: the logo's haloed cursor as a moving character (halo + arrow crops of the lockup).
import React from 'react';
import {useCurrentFrame} from 'remotion';
import {INK} from '../brand';
import {breath, echoRings, type HaloPulse} from '../motion';
import {HALO, LockupSpace, LogoPart, TIP} from './Logo';

export const HaloCursor: React.FC<{
  readonly x: number; // screen position of the arrow's tip
  readonly y: number;
  readonly scale: number; // source px -> screen px
  readonly tilt?: number; // degrees, about the tip
  readonly pressed?: number; // 0..1
  readonly pulse?: HaloPulse;
  readonly pulseAt?: readonly number[]; // frames (in this component's time) where the halo pulses
  readonly haloOpacity?: number; // hidden while a portal ring stands in for it
  readonly style?: React.CSSProperties; // opacity / filter on the whole cursor
}> = ({
  x,
  y,
  scale,
  tilt = 0,
  pressed = 0,
  pulse = 'echo',
  pulseAt = [],
  haloOpacity = 1,
  style,
}) => {
  const frame = useCurrentFrame();

  // breath: the halo itself lifts and swells
  let lift = 0;
  let swell = 1;
  if (pulse === 'breath') {
    for (const at of pulseAt) {
      const b = breath(frame, at);
      lift += b.lift;
      swell += b.scale - 1;
    }
  }

  // echo: rings in the halo's shape leave it and dissolve
  const rings =
    pulse === 'echo' ? pulseAt.flatMap((at) => echoRings(frame, at)).filter((r) => r.opacity > 0.001) : [];

  const s = scale;
  return (
    <LockupSpace x={x} y={y} scale={s} style={style}>
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          width: 0,
          height: 0,
          transformOrigin: `${TIP.x * s}px ${TIP.y * s}px`,
          rotate: `${tilt}deg`,
        }}
      >
        {rings.length > 0 ? (
          <svg
            width={1}
            height={1}
            style={{position: 'absolute', left: 0, top: 0, overflow: 'visible', pointerEvents: 'none'}}
          >
            {rings.map((r, i) => (
              <ellipse
                key={i}
                cx={HALO.cx * s}
                cy={HALO.cy * s}
                rx={HALO.rx * s * r.scale}
                ry={HALO.ry * s * r.scale}
                transform={`rotate(${HALO.angle} ${HALO.cx * s} ${HALO.cy * s})`}
                fill="none"
                stroke={INK}
                strokeWidth={HALO.stroke * s * r.strokeScale}
                opacity={r.opacity * haloOpacity}
              />
            ))}
          </svg>
        ) : null}
        <LogoPart
          part="halo"
          scale={s}
          style={{
            opacity: haloOpacity,
            translate: `0px ${(-lift * 24 + pressed * 6) * s}px`,
            scale: String(swell),
          }}
        />
        <LogoPart part="arrow" scale={s} style={{scale: String(1 - 0.07 * pressed)}} />
      </div>
    </LockupSpace>
  );
};
