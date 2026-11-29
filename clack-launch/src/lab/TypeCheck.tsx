// TypeCheck.tsx: free Google serifs next to the real wordmark, to pick the film's type.
import {loadFont as crimson} from '@remotion/google-fonts/CrimsonPro';
import {loadFont as caslon} from '@remotion/google-fonts/LibreCaslonText';
import {loadFont as newsreader} from '@remotion/google-fonts/Newsreader';
import {loadFont as sourceSerif} from '@remotion/google-fonts/SourceSerif4';
import {loadFont as tinos} from '@remotion/google-fonts/Tinos';
import React from 'react';
import {AbsoluteFill} from 'remotion';
import {INK, MUTED} from '../brand';
import {LockupSpace, LogoPart} from '../components/Logo';
import {Grain, Paper} from '../components/Paper';

const FONTS = [
  {name: 'Newsreader', family: newsreader('normal', {weights: ['400'], subsets: ['latin']}).fontFamily},
  {name: 'Tinos (Times metrics)', family: tinos('normal', {weights: ['400'], subsets: ['latin']}).fontFamily},
  {name: 'Source Serif 4', family: sourceSerif('normal', {weights: ['400'], subsets: ['latin']}).fontFamily},
  {name: 'Libre Caslon Text', family: caslon('normal', {weights: ['400'], subsets: ['latin']}).fontFamily},
  {name: 'Crimson Pro', family: crimson('normal', {weights: ['400'], subsets: ['latin']}).fontFamily},
];

export const TypeCheck: React.FC = () => (
  <AbsoluteFill>
    <Paper>
      <LockupSpace x={120} y={60} scale={0.3} anchor={{x: 402, y: 354}}>
        <LogoPart part="halo" scale={0.3} />
        <LogoPart part="arrow" scale={0.3} />
        <LogoPart part="word" scale={0.3} />
      </LockupSpace>
      {FONTS.map((f, i) => (
        <div key={f.name} style={{position: 'absolute', left: 120, top: 250 + i * 162}}>
          <div style={{fontFamily: f.family, fontSize: 84, color: INK, lineHeight: 1}}>
            Every model runs on your Mac. Clack
          </div>
          <div style={{fontFamily: f.family, fontSize: 24, color: MUTED, marginTop: 14}}>{f.name}</div>
        </div>
      ))}
    </Paper>
    <Grain />
  </AbsoluteFill>
);
