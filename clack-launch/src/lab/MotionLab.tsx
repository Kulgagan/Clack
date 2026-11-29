// MotionLab.tsx: pick the film's feel. Top row: two cursor springs. Bottom row: two halo pulses.
import React from 'react';
import {AbsoluteFill, useCurrentFrame} from 'remotion';
import {INK, INK_2, MUTED, SERIF} from '../brand';
import {HaloCursor} from '../components/HaloCursor';
import {Grain, Paper} from '../components/Paper';
import {glide, type CursorSpring, type HaloPulse} from '../motion';

const W = 960;
const H = 540;
const SCALE = 0.36;
const REST = {x: 470, y: 250}; // the arrow's tip at rest, panel coordinates
const GLIDE_START = 12;
const GLIDE_FRAMES = 34;
const PULSES = [24, 92];

const Label: React.FC<{readonly title: string; readonly sub: string}> = ({title, sub}) => (
  <div style={{position: 'absolute', left: 44, top: 36, fontFamily: SERIF}}>
    <div style={{fontSize: 34, color: INK, fontWeight: 500}}>{title}</div>
    <div style={{fontSize: 22, color: MUTED, marginTop: 6}}>{sub}</div>
  </div>
);

const SpringPanel: React.FC<{readonly which: CursorSpring}> = ({which}) => {
  const frame = useCurrentFrame();
  const g = glide(frame, GLIDE_START, GLIDE_FRAMES, {x: -140, y: 700}, REST, which);
  return <HaloCursor x={g.x} y={g.y} scale={SCALE} tilt={g.tilt} />;
};

const PulsePanel: React.FC<{readonly pulse: HaloPulse}> = ({pulse}) => (
  <HaloCursor x={REST.x} y={REST.y} scale={SCALE} pulse={pulse} pulseAt={PULSES} />
);

const Panel: React.FC<{
  readonly left: number;
  readonly top: number;
  readonly children: React.ReactNode;
}> = ({left, top, children}) => (
  <div style={{position: 'absolute', left, top, width: W, height: H, overflow: 'hidden'}}>
    <Paper>{children}</Paper>
  </div>
);

export const MotionLab: React.FC = () => (
  <AbsoluteFill>
    <Panel left={0} top={0}>
      <Label title="A · Glide" sub="Cursor spring: eases in, no overshoot" />
      <SpringPanel which="glide" />
    </Panel>
    <Panel left={W} top={0}>
      <Label title="B · Settle" sub="Cursor spring: overshoots 6%, then settles" />
      <SpringPanel which="settle" />
    </Panel>
    <Panel left={0} top={H}>
      <Label title="1 · Echo" sub="Halo pulse: rings in its shape lift off and dissolve" />
      <PulsePanel pulse="echo" />
    </Panel>
    <Panel left={W} top={H}>
      <Label title="2 · Breath" sub="Halo pulse: the halo itself lifts and swells" />
      <PulsePanel pulse="breath" />
    </Panel>
    <div style={{position: 'absolute', left: W - 0.5, top: 0, width: 1, height: 2 * H, background: INK_2, opacity: 0.14}} />
    <div style={{position: 'absolute', left: 0, top: H - 0.5, width: 2 * W, height: 1, background: INK_2, opacity: 0.14}} />
    <Grain />
  </AbsoluteFill>
);
