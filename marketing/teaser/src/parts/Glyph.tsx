// Glyph.tsx: small white pictograms on soft tinted tiles: the things you get stuck on. Drawn here
// (no third-party marks), in a 100 x 100 box.
import React from 'react';
import {SERIF} from '../lib/font';

export type GlyphName = 'question' | 'wheel' | 'terminal' | 'warning' | 'braces' | 'gear' | 'progress';

const W = '#FFFFFF';

const gear = () => {
  const n = 8;
  const pts: string[] = [];
  for (let i = 0; i < n * 4; i++) {
    const a = (i / (n * 4)) * Math.PI * 2;
    const r = i % 4 < 2 ? 30 : 23;
    pts.push(`${50 + Math.cos(a) * r},${50 + Math.sin(a) * r}`);
  }
  return pts.join(' ');
};

export const Glyph: React.FC<{name: GlyphName; t: number}> = ({name, t}) => {
  switch (name) {
    case 'question':
      return (
        <text x={50} y={73} textAnchor="middle" fontFamily={SERIF} fontSize={66} fill={W}>
          ?
        </text>
      );
    case 'braces':
      return (
        <text x={50} y={68} textAnchor="middle" fontFamily={SERIF} fontSize={50} fill={W} letterSpacing={2}>
          {'{ }'}
        </text>
      );
    case 'terminal':
      return (
        <g fill="none" stroke={W} strokeWidth={7} strokeLinecap="round" strokeLinejoin="round">
          <path d="M27 36 L41 50 L27 64" />
          <path d="M49 66 L72 66" opacity={0.5 + 0.5 * (Math.sin(t * 9) > 0 ? 1 : 0)} />
        </g>
      );
    case 'warning':
      return (
        <g>
          <path d="M50 22 L80 74 L20 74 Z" fill="none" stroke={W} strokeWidth={6.5} strokeLinejoin="round" />
          <path d="M50 42 L50 57" stroke={W} strokeWidth={6.5} strokeLinecap="round" />
          <circle cx={50} cy={65.5} r={3.6} fill={W} />
        </g>
      );
    case 'gear':
      return (
        <g transform={`rotate(${t * 40} 50 50)`}>
          <polygon points={gear()} fill={W} strokeLinejoin="round" stroke={W} strokeWidth={3} />
          <circle cx={50} cy={50} r={10} fill="rgba(0,0,0,0.12)" />
        </g>
      );
    case 'wheel': {
      // the spinning "stuck" wheel: soft wedges, turning
      const wedges = 8;
      return (
        <g transform={`rotate(${t * 220} 50 50)`}>
          {Array.from({length: wedges}, (_, i) => {
            const a0 = (i / wedges) * Math.PI * 2;
            const a1 = ((i + 1) / wedges) * Math.PI * 2;
            const r = 27;
            return (
              <path
                key={i}
                d={`M50 50 L${50 + Math.cos(a0) * r} ${50 + Math.sin(a0) * r} A${r} ${r} 0 0 1 ${50 + Math.cos(a1) * r} ${50 + Math.sin(a1) * r} Z`}
                fill={W}
                opacity={0.25 + 0.75 * (i / wedges)}
              />
            );
          })}
        </g>
      );
    }
    case 'progress':
      return (
        <g>
          <rect x={18} y={45} width={64} height={11} rx={5.5} fill="rgba(255,255,255,0.35)" />
          <rect x={18} y={45} width={38} height={11} rx={5.5} fill={W} />
        </g>
      );
  }
};
