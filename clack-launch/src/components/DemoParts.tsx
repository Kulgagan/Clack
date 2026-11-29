// DemoParts.tsx: the pieces of the hero demo: the user's own cursor, Liquid Glass (as the app draws its
// bubble and caption, LiquidGlass.swift), the keycaps, and the stand-in editor the buddy points into.
import React from 'react';
import {INK, INK_2, MUTED, SANS, SERIF} from '../brand';

// ---------------------------------------------------------------------------
// The user's cursor: the black macOS arrow with a white rim. Tip at (x, y).
// ---------------------------------------------------------------------------
export const UserCursor: React.FC<{readonly x: number; readonly y: number; readonly height: number}> = ({
  x,
  y,
  height,
}) => {
  const u = height / 28;
  return (
    <svg
      viewBox="0 0 20 28"
      width={20 * u}
      height={28 * u}
      style={{
        position: 'absolute',
        left: x - 1.5 * u,
        top: y - 1.5 * u,
        overflow: 'visible',
        filter: `drop-shadow(0 ${u}px ${1.6 * u}px rgba(0,0,0,0.28))`,
      }}
    >
      <path
        d="M1.5 1.5 L1.5 22.5 L6.6 17.6 L10.1 25.6 L13.6 24.1 L10.2 16.3 L17.2 16.3 Z"
        fill="#111"
        stroke="#fff"
        strokeWidth={1.4}
        strokeLinejoin="round"
      />
    </svg>
  );
};

// ---------------------------------------------------------------------------
// Liquid Glass: a clear lens rim and a frosted middle. Used only where the app uses it
// (the bubble by the cursor and the caption).
// ---------------------------------------------------------------------------
export const Glass: React.FC<{
  readonly radius: number;
  readonly style?: React.CSSProperties;
  readonly children?: React.ReactNode;
}> = ({radius, style, children}) => (
  <div
    style={{
      position: 'absolute',
      borderRadius: radius,
      background: 'linear-gradient(180deg, rgba(255,255,255,0.68), rgba(255,255,255,0.36))',
      backdropFilter: 'blur(16px) saturate(1.6)',
      WebkitBackdropFilter: 'blur(16px) saturate(1.6)',
      boxShadow:
        'inset 0 1px 0 rgba(255,255,255,0.95), inset 0 0 0 1px rgba(255,255,255,0.45), inset 0 -2px 3px rgba(17,17,17,0.05), 0 14px 34px rgba(17,17,17,0.13), 0 2px 6px rgba(17,17,17,0.08)',
      ...style,
    }}
  >
    <div
      style={{
        position: 'absolute',
        inset: 0,
        borderRadius: radius,
        padding: 1.5,
        background:
          'linear-gradient(160deg, rgba(255,255,255,0.95), rgba(255,255,255,0.12) 38%, rgba(255,255,255,0.04) 62%, rgba(255,255,255,0.75))',
        WebkitMask: 'linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0)',
        WebkitMaskComposite: 'xor',
        maskComposite: 'exclude',
        pointerEvents: 'none',
      }}
    />
    {children}
  </div>
);

// ---------------------------------------------------------------------------
// A keycap in the film's own paper look (the app shows no keycaps; this is the film explaining).
// ---------------------------------------------------------------------------
export const Keycap: React.FC<{readonly symbol: string; readonly size: number; readonly down: number}> = ({
  symbol,
  size,
  down,
}) => (
  <div
    style={{
      position: 'relative',
      width: size,
      height: size,
      borderRadius: size * 0.24,
      background: 'linear-gradient(180deg, #FCFAF6 0%, #F1ECE3 100%)',
      border: '1px solid rgba(17,17,17,0.14)',
      boxShadow: `0 ${4 - 3 * down}px 0 rgba(17,17,17,${0.1 - 0.04 * down}), 0 ${12 - 8 * down}px ${26 - 14 * down}px rgba(17,17,17,0.09), inset 0 1px 0 #fff`,
      translate: `0px ${3 * down}px`,
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      fontFamily: SANS,
      fontWeight: 500,
      fontSize: size * 0.48,
      color: INK,
    }}
  >
    {symbol}
  </div>
);

// ---------------------------------------------------------------------------
// A stand-in editor (not a real product): grey window controls so Ember stays the only accent.
// ---------------------------------------------------------------------------
const iconStroke = {fill: 'none', stroke: INK_2, strokeWidth: 1.7, strokeLinecap: 'round', strokeLinejoin: 'round'} as const;

const ToolIcon: React.FC<{readonly cx: number; readonly children: React.ReactNode}> = ({cx, children}) => (
  <div
    style={{
      position: 'absolute',
      left: cx - 19,
      top: 12,
      width: 38,
      height: 32,
      borderRadius: 8,
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      opacity: 0.82,
    }}
  >
    {children}
  </div>
);

const Poster: React.FC = () => (
  <div
    style={{
      width: 400,
      height: 530,
      background: '#FFFFFF',
      boxShadow: '0 1px 2px rgba(17,17,17,0.06), 0 8px 24px rgba(17,17,17,0.08)',
      position: 'relative',
      overflow: 'hidden',
    }}
  >
    <div
      style={{
        position: 'absolute',
        top: 44,
        left: 0,
        right: 0,
        textAlign: 'center',
        fontFamily: SANS,
        fontWeight: 600,
        fontSize: 11,
        letterSpacing: '0.22em',
        color: MUTED,
      }}
    >
      THE MEADOW SCHOOL PRESENTS
    </div>
    <div
      style={{
        position: 'absolute',
        top: 70,
        left: 0,
        right: 0,
        textAlign: 'center',
        fontFamily: SERIF,
        fontSize: 58,
        lineHeight: 1.02,
        color: INK,
        letterSpacing: '-0.01em',
      }}
    >
      Spring
      <br />
      Recital
    </div>
    <svg width={400} height={220} style={{position: 'absolute', top: 206, left: 0}}>
      <path d="M95 220 L95 120 A105 105 0 0 1 305 120 L305 220 Z" fill="#E4DED4" />
      <circle cx={200} cy={112} r={34} fill="#C9C1B4" />
      <path d="M95 220 Q150 168 200 196 Q250 222 305 178 L305 220 Z" fill="#D3CBBE" />
    </svg>
    <div
      style={{position: 'absolute', top: 452, left: 0, right: 0, textAlign: 'center', fontFamily: SANS, fontWeight: 500, fontSize: 16, color: INK_2}}
    >
      Friday, May 15 · 7 pm
    </div>
    <div
      style={{position: 'absolute', top: 478, left: 0, right: 0, textAlign: 'center', fontFamily: SANS, fontSize: 13, color: MUTED}}
    >
      Main Hall · Free entry
    </div>
  </div>
);

export const EditorWindow: React.FC<{
  readonly x: number;
  readonly y: number;
  readonly w: number;
  readonly h: number;
  readonly sidebar: boolean;
  readonly posterScale: number;
}> = ({x, y, w, h, sidebar, posterScale}) => {
  const side = sidebar ? 200 : 0;
  const right = (i: number) => w - 44 - 52 * i; // toolbar slots from the right; slot 0 is Export
  return (
    <div
      style={{
        position: 'absolute',
        left: x,
        top: y,
        width: w,
        height: h,
        borderRadius: 18,
        overflow: 'hidden',
        background: '#FDFCFA',
        boxShadow: '0 0 0 1px rgba(17,17,17,0.08), 0 30px 80px rgba(17,17,17,0.14), 0 6px 18px rgba(17,17,17,0.08)',
      }}
    >
      {/* title bar with the toolbar */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          width: w,
          height: 56,
          background: '#F6F4F0',
          borderBottom: '1px solid rgba(17,17,17,0.08)',
        }}
      >
        {[0, 1, 2].map((i) => (
          <div
            key={i}
            style={{
              position: 'absolute',
              left: 22 + 22 * i,
              top: 21,
              width: 14,
              height: 14,
              borderRadius: '50%',
              background: '#DAD5CC',
              boxShadow: 'inset 0 0 0 1px rgba(17,17,17,0.08)',
            }}
          />
        ))}
        <div
          style={{
            position: 'absolute',
            left: sidebar ? 0 : 92,
            width: sidebar ? w : 260,
            top: 0,
            height: 56,
            lineHeight: '56px',
            textAlign: sidebar ? 'center' : 'left',
            fontFamily: SANS,
            fontWeight: 600,
            fontSize: 17,
            color: INK_2,
          }}
        >
          Recital poster
        </div>
        <ToolIcon cx={right(3)}>
          <span style={{fontFamily: SANS, fontWeight: 600, fontSize: 18, color: INK_2}}>Aa</span>
        </ToolIcon>
        <ToolIcon cx={right(2)}>
          <svg width={24} height={24} viewBox="0 0 24 24">
            <circle cx={9} cy={9} r={5.5} {...iconStroke} />
            <rect x={10.5} y={10.5} width={9.5} height={9.5} rx={1.5} {...iconStroke} />
          </svg>
        </ToolIcon>
        <ToolIcon cx={right(1)}>
          <svg width={24} height={24} viewBox="0 0 24 24">
            <rect x={3.5} y={5} width={17} height={14} rx={2} {...iconStroke} />
            <path d="M5 17 L10 12 L13.5 15 L16 13 L19.5 16.5" {...iconStroke} />
            <circle cx={15.5} cy={9} r={1.4} fill={INK_2} />
          </svg>
        </ToolIcon>
        <div style={{position: 'absolute', left: right(0) - 26, top: 18, width: 1, height: 20, background: 'rgba(17,17,17,0.14)'}} />
        {/* Export: a page with an arrow leaving it (icon only, the kind of button you hunt for) */}
        <ToolIcon cx={right(0)}>
          <svg width={24} height={24} viewBox="0 0 24 24">
            <path d="M14 3.5 H7 A2 2 0 0 0 5 5.5 V18.5 A2 2 0 0 0 7 20.5 H17 A2 2 0 0 0 19 18.5 V8.5 Z" {...iconStroke} />
            <path d="M14 3.5 V8.5 H19" {...iconStroke} />
            <path d="M12 17 V11 M9.4 13.4 L12 10.8 L14.6 13.4" {...iconStroke} />
          </svg>
        </ToolIcon>
      </div>

      {/* pages sidebar (wide only) */}
      {sidebar ? (
        <div
          style={{
            position: 'absolute',
            left: 0,
            top: 56,
            width: side,
            height: h - 56,
            background: '#F7F5F1',
            borderRight: '1px solid rgba(17,17,17,0.07)',
          }}
        >
          {[0, 1].map((i) => (
            <div key={i} style={{position: 'absolute', left: 52, top: 30 + i * 196}}>
              <div
                style={{
                  width: 96,
                  height: 127,
                  background: '#fff',
                  borderRadius: 3,
                  boxShadow:
                    i === 0
                      ? '0 0 0 2.5px rgba(17,17,17,0.55), 0 2px 6px rgba(17,17,17,0.1)'
                      : '0 0 0 1px rgba(17,17,17,0.1), 0 2px 6px rgba(17,17,17,0.06)',
                  position: 'relative',
                  overflow: 'hidden',
                }}
              >
                {i === 0 ? (
                  <>
                    <div style={{position: 'absolute', left: 22, top: 18, width: 52, height: 6, background: '#3D3934', borderRadius: 2}} />
                    <div style={{position: 'absolute', left: 28, top: 28, width: 40, height: 6, background: '#3D3934', borderRadius: 2}} />
                    <div style={{position: 'absolute', left: 24, top: 52, width: 48, height: 44, background: '#E4DED4', borderRadius: '24px 24px 0 0'}} />
                  </>
                ) : (
                  <>
                    <div style={{position: 'absolute', left: 16, top: 20, width: 64, height: 5, background: '#C9C1B4', borderRadius: 2}} />
                    <div style={{position: 'absolute', left: 16, top: 34, width: 56, height: 4, background: '#E4DED4', borderRadius: 2}} />
                    <div style={{position: 'absolute', left: 16, top: 44, width: 60, height: 4, background: '#E4DED4', borderRadius: 2}} />
                    <div style={{position: 'absolute', left: 16, top: 54, width: 48, height: 4, background: '#E4DED4', borderRadius: 2}} />
                  </>
                )}
              </div>
              <div style={{marginTop: 8, textAlign: 'center', fontFamily: SANS, fontSize: 13, color: MUTED}}>{i + 1}</div>
            </div>
          ))}
        </div>
      ) : null}

      {/* the canvas with the poster */}
      <div
        style={{
          position: 'absolute',
          left: side,
          top: 56,
          width: w - side,
          height: h - 56,
          background: '#ECE8E1',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <div style={{scale: String(posterScale)}}>
          <Poster />
        </div>
      </div>
    </div>
  );
};
