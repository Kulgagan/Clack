// Hook.tsx (0.0-2.4 s, sky): "Stuck?" among the things people get stuck on, floating at different
// depths (the near and far ones out of focus). The film opens already moving: motion onset is the
// strongest pull on attention there is, and a question opens a gap the viewer wants closed.
import React from 'react';
import {css, mix, Theme, WHITE} from '../lib/color';
import {clamp, E, lerp, prog, rng, spring} from '../lib/ease';
import {Glyph, GlyphName} from '../parts/Glyph';
import {Letters} from '../parts/Letters';
import {C, HOOK} from '../timeline';
import {by} from '../format';

type Tile = {g: GlyphName; x: number; y: number; z: number; s: number; r: number; d: number};
// z: 1 is in focus; nearer (>1) and farther (<1) blur
export const TILES: Tile[] = by<Tile[]>([
  {g: 'question', x: 230, y: 470, z: 1.0, s: 150, r: -9, d: 0.0},
  {g: 'wheel', x: 540, y: 320, z: 0.86, s: 122, r: 7, d: 0.05},
  {g: 'terminal', x: 860, y: 470, z: 0.92, s: 136, r: -5, d: 0.1},
  {g: 'warning', x: 880, y: 1010, z: 1.1, s: 156, r: 10, d: 0.03},
  {g: 'braces', x: 150, y: 920, z: 1.32, s: 184, r: -12, d: 0.08},
  {g: 'gear', x: 900, y: 1380, z: 1.26, s: 166, r: 9, d: 0.12},
  {g: 'progress', x: 200, y: 1360, z: 0.82, s: 124, r: 6, d: 0.14},
  {g: 'question', x: 560, y: 1580, z: 0.74, s: 104, r: -7, d: 0.17},
], [
  {g: 'question', x: 600, y: 300, z: 1.0, s: 118, r: -9, d: 0.0},
  {g: 'wheel', x: 836, y: 168, z: 0.86, s: 96, r: 7, d: 0.05},
  {g: 'terminal', x: 1110, y: 176, z: 0.92, s: 104, r: -5, d: 0.1},
  {g: 'warning', x: 1350, y: 300, z: 1.08, s: 126, r: 10, d: 0.03},
  {g: 'braces', x: 318, y: 560, z: 1.32, s: 150, r: -12, d: 0.08},
  {g: 'gear', x: 1622, y: 548, z: 1.26, s: 140, r: 9, d: 0.12},
  {g: 'progress', x: 470, y: 846, z: 0.8, s: 92, r: 6, d: 0.14},
  {g: 'question', x: 1480, y: 840, z: 0.76, s: 84, r: -7, d: 0.17},
]);
const R = rng(7);
const PHASE = TILES.map(() => R() * Math.PI * 2);

export const hookShake = (t: number) => {
  const s = t - HOOK.shake;
  if (s < 0 || s > 0.42) return 0;
  return 15 * Math.sin(2 * Math.PI * 7.5 * s) * Math.exp(-s / 0.13);
};

export const Hook: React.FC<{t: number; th: Theme; camX: number}> = ({t, th, camX}) => {
  if (t > HOOK.out + 0.6) return null;
  const tileA = mix(th.accent, WHITE, 0.28);
  const tileB = th.accent;
  return (
    <>
      {TILES.map((tile, i) => {
        // in: flies in from outside along the line from the centre, springing into place
        const dir = {x: tile.x - C.x, y: tile.y - C.y};
        const len = Math.hypot(dir.x, dir.y) || 1;
        const pin = spring(t + 0.34 - tile.d, 0.66, 0.78);
        const fly = (1 - pin) * 700;
        // float
        const fx = Math.sin(t * 1.7 + PHASE[i]) * 7;
        const fy = Math.cos(t * 1.3 + PHASE[i]) * 9;
        const fr = Math.sin(t * 1.1 + PHASE[i]) * 4;
        // depth: near tiles slide past faster than the camera, far ones lag (parallax)
        const x = tile.x + (dir.x / len) * fly + fx - camX * (tile.z - 1) * 1.1;
        const y = tile.y + (dir.y / len) * fly + fy;
        const size = tile.s * tile.z * lerp(0.6, 1, clamp(pin));
        const pin2 = spring(t + 0.34 - tile.d + 1 / 480, 0.66, 0.78);
        const speed = Math.abs(pin2 - pin) * 480 * 700; // px/s along its flight
        const dof = Math.abs(tile.z - 1) * 16 + (speed / 240) * 0.35;
        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              left: x - size / 2,
              top: y - size / 2,
              width: size,
              height: size,
              borderRadius: size * 0.28,
              background: `linear-gradient(155deg, ${css(tileA)} 0%, ${css(tileB)} 100%)`,
              boxShadow: `0 ${size * 0.14}px ${size * 0.32}px ${css(mix(th.accent, WHITE, 0.2), 0.32)}, inset 0 ${size * 0.03}px ${size * 0.05}px rgba(255,255,255,0.55), inset 0 -${size * 0.05}px ${size * 0.12}px ${css(mix(th.accent, th.ink, 0.25), 0.18)}`,
              transform: `rotate(${tile.r + fr + (1 - pin) * 25}deg)`,
              filter: dof > 0.3 ? `blur(${dof}px)` : undefined,
              opacity: clamp(pin * 1.5),
            }}
          >
            <svg viewBox="0 0 100 100" width={size} height={size} style={{position: 'absolute', inset: 0}}>
              <Glyph name={tile.g} t={t} />
            </svg>
          </div>
        );
      })}
      <Letters
        text="Stuck?"
        t={t}
        at={HOOK.textIn}
        x={C.x}
        y={by(700, 440)}
        size={by(176, 132)}
        color={th.ink}
        alpha={0.92}
        stagger={0.045}
        dur={0.6}
        blur={22}
        rise={0.42}
        shakeX={hookShake(t)}
      />
    </>
  );
};

/** How far the hook has been pushed out (for the scene's own exit flourish). */
export const hookOut = (t: number) => E.in(prog(t, HOOK.out - 0.04, HOOK.out + 0.36));
