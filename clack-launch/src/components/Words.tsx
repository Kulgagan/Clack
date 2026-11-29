// Words.tsx: editorial type that resolves word by word (blur -> sharp), then holds dead still.
import React from 'react';
import {Easing, interpolate, useCurrentFrame} from 'remotion';
import {INK, SERIF} from '../brand';

export type VisualLine = {
  readonly text: string;
  readonly start: number; // frame the line's first word (of its sentence) starts
  readonly firstIndex?: number; // this visual line's first word index within its sentence
};

const ease = Easing.bezier(0.16, 1, 0.3, 1);
const easeIn = Easing.bezier(0.5, 0, 0.75, 0);

/** One word: blur 10 px -> 0 and fade in over `inFrames`, then optionally blur out. */
export const Word: React.FC<{
  readonly children: string;
  readonly at: number;
  readonly inFrames: number;
  readonly exitAt?: number;
  readonly exitFrames?: number;
  readonly style?: React.CSSProperties;
}> = ({children, at, inFrames, exitAt, exitFrames = 12, style}) => {
  const frame = useCurrentFrame();
  const p = interpolate(frame, [at, at + inFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: ease,
  });
  const q =
    exitAt === undefined
      ? 0
      : interpolate(frame, [exitAt, exitAt + exitFrames], [0, 1], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
          easing: easeIn,
        });
  const blur = (1 - p) * 10 + q * 14;
  return (
    <span
      style={{
        display: 'inline-block',
        whiteSpace: 'pre',
        opacity: Math.min(1, p * 1.6) * (1 - q),
        filter: blur > 0.05 ? `blur(${blur}px)` : undefined,
        ...style,
      }}
    >
      {children}
    </span>
  );
};

/** Centered lines of serif type, each word timed from its sentence's start. */
export const Lines: React.FC<{
  readonly lines: readonly VisualLine[];
  readonly fontSize: number;
  readonly stagger: number;
  readonly inFrames: number;
  readonly exitAt?: number;
  readonly exitFrames?: number;
  readonly lineHeight?: number;
  readonly color?: string;
  readonly align?: 'center' | 'left';
}> = ({lines, fontSize, stagger, inFrames, exitAt, exitFrames, lineHeight = 1.14, color = INK, align = 'center'}) => (
  <div
    style={{
      fontFamily: SERIF,
      fontWeight: 400,
      fontSize,
      lineHeight,
      letterSpacing: '-0.012em',
      color,
      textAlign: align,
    }}
  >
    {lines.map((line) => {
      const words = line.text.split(' ');
      return (
        <div key={line.text} style={{whiteSpace: 'nowrap'}}>
          {words.map((w, i) => (
            <Word
              key={`${w}-${i}`}
              at={line.start + ((line.firstIndex ?? 0) + i) * stagger}
              inFrames={inFrames}
              exitAt={exitAt === undefined ? undefined : exitAt + Math.min(i, 3)}
              exitFrames={exitFrames}
            >
              {i < words.length - 1 ? `${w} ` : w}
            </Word>
          ))}
        </div>
      );
    })}
  </div>
);
