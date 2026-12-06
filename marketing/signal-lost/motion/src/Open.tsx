import React from "react";
import { AbsoluteFill, Img, staticFile, useCurrentFrame } from "remotion";
import { clamp, in3, io3, lerp, out3, out5, outExpo, ramp, settle } from "./anim";
import { MotionBlur, Waveform, textWidth, useFonts } from "./fx";
import { WHITE } from "./brand";

// Open: the title sequence between the station (s00) and the train (s02b), 96 frames (film 5.0-9.0 s).
// It starts on the billboard picture s00 ends on (plates/s00_end.png), still being pushed into, and lets Clack's
// pointer loose: it writes "Ask out loud.", lights up for "It answers.", points at "And points.", then
// "Anywhere." and a field of Mac screens rush the camera until one of them, the laptop screen of s02b
// (plates/s02b_start.png), fills the frame exactly on the last frame.
export const OPEN_FRAMES = 96;
const W = 1920, H = 804, CX = W / 2, CY = H / 2;
const BG = "#090b08";                      // the billboard's black as s00 renders it
const INK = "#eeeae2", DIM = "rgba(238,234,226,0.62)", AMBER = "#f3b56a";

// the push carries on from s00 (its end speed is ~3 % of the frame per frame) and dies away
const PUSH_RATE = 0.0299, PUSH_TAU = 5;
const push = (f: number) => 1 + PUSH_RATE * PUSH_TAU * (1 - Math.exp(-(f + 1) / PUSH_TAU));

// the lockup as the billboard shows it: 37.7 % of the frame wide, centred
const LW = W * 0.377, K = LW / 723.2;
const LX = CX - LW / 2, LY = CY - (227.25 * K) / 2;
const CUR_W = 165.6 * K, CUR_H = 226.35 * K;
const TIP = { x: 0.389, y: 0.288 };        // the arrow's tip inside logo-cursor.png
const TIP0 = { x: LX + TIP.x * CUR_W, y: LY + TIP.y * CUR_H };
const WORD = { x: LX + 215.6 * K, y: LY + 72 * K, w: 507.6 * K, h: 155.25 * K };

const FS = 150;                            // title size
const SF = (w: number, s = FS) => `${w} ${s}px SF`;
const NY = (s = FS) => `400 ${s}px NY`;

type Run = { t: string; font: string; css: React.CSSProperties };
const runs = (a: string, b: string): Run[] => [
  { t: a, font: SF(700), css: { fontFamily: "SF", fontWeight: 700, letterSpacing: "-0.02em" } },
  { t: b, font: NY(), css: { fontFamily: "NY", fontWeight: 400 } },
];
const L1 = runs("Ask", " out loud."), L2 = runs("It", " answers."), L3 = runs("And", " points.");
const widths = (L: Run[]) => L.map((r) => textWidth(r.t, r.font) * (r.css.letterSpacing ? 0.985 : 1));

const Line: React.FC<{ L: Run[]; x: number; y: number; reveal?: number; colors?: string[]; style?: React.CSSProperties }> =
  ({ L, x, y, reveal = 1e5, colors, style }) => (
    <div style={{ position: "absolute", left: x, top: y - FS * 0.56, width: 4000, height: FS * 1.2, whiteSpace: "pre", fontSize: FS,
      lineHeight: `${FS * 1.2}px`, color: INK, clipPath: `inset(-40% ${Math.max(0, 4000 - reveal)}px -40% -200px)`, ...style }}>
      {L.map((r, i) => <span key={i} style={{ ...r.css, color: colors?.[i] ?? INK }}>{r.t}</span>)}
    </div>
  );

const Cursor: React.FC<{ x: number; y: number; s: number; glow?: number; opacity?: number; blur?: number; rot?: number }> =
  ({ x, y, s, glow = 0, opacity = 1, blur = 0, rot = 0 }) => {
    const w = CUR_W * s, h = CUR_H * s;
    return (
      <div style={{ position: "absolute", left: x - TIP.x * w, top: y - TIP.y * h, width: w, height: h, opacity,
        transform: `rotate(${rot}deg)`, transformOrigin: `${TIP.x * 100}% ${TIP.y * 100}%` }}>
        {glow > 0 && <div style={{ position: "absolute", left: w * 0.05, top: -h * 0.12, width: w * 0.9, height: h * 0.5,
          borderRadius: "50%", background: `radial-gradient(closest-side, rgba(255,214,160,${0.55 * glow}), rgba(255,190,120,${0.18 * glow}) 55%, transparent)`,
          filter: "blur(10px)", mixBlendMode: "plus-lighter" }} />}
        <Img src={staticFile("logo-cursor.png")} style={{ width: w, height: h, filter: `${WHITE}${blur ? ` blur(${blur}px)` : ""}` }} />
      </div>
    );
  };

// Light from a train that is not there: soft horizontal streaks sliding left to right behind the titles,
// quickening through the whips (the station's train, remembered).
const STREAKS = [[0.18, 0.05, 1.0, 0.10], [0.31, 0.02, 1.6, 0.07], [0.62, 0.035, 1.25, 0.09], [0.78, 0.07, 0.8, 0.06], [0.9, 0.025, 2.0, 0.05]];
const Streaks: React.FC<{ f: number; on: number }> = ({ f, on }) => {
  if (on <= 0) return null;
  const travel = f * 38 + 900 * (in3(ramp(f, 23, 28)) + in3(ramp(f, 44.6, 49)) + in3(ramp(f, 64, 70)));
  return <AbsoluteFill style={{ opacity: on, mixBlendMode: "plus-lighter" }}>
    {STREAKS.map(([y, h, sp, a], i) => {
      const len = 900 + i * 260, x = ((travel * sp + i * 733) % (W + len * 2)) - len;
      return <div key={i} style={{ position: "absolute", left: x, top: y * H - (h * H) / 2, width: len, height: h * H,
        background: `linear-gradient(90deg, transparent, rgba(225,240,220,${a}) 45%, rgba(255,250,235,${a * 1.3}) 60%, transparent)`,
        filter: "blur(18px)", borderRadius: h * H }} />;
    })}
  </AbsoluteFill>;
};

// the screens that rush the camera: x, y (px at the hero's depth), dz (nearer than the hero), turn, image
const CARDS: [number, number, number, number, string][] = [
  [-1180, -430, 2300, 9, "cards/dia-evaporation.png"],
  [1250, 380, 2050, -10, "cards/home-amber.png"],
  [1150, -470, 1500, -7, "cards/main-0300.jpg"],
  [-1300, 420, 1250, 8, "cards/home-sky.png"],
  [-760, -120, 650, 5, "cards/dia-base.png"],
  [820, 160, 420, -5, "cards/main-0560.jpg"],
];
const P = 1600;                            // CSS perspective (px)

export const Open: React.FC = () => {
  useFonts();
  const f = useCurrentFrame();
  const S = push(f);
  const at = (p: { x: number; y: number }) => ({ x: CX + (p.x - CX) * S, y: CY + (p.y - CY) * S });

  // ---------------------------------------------------------------- the lines (measured once fonts are in)
  const w1 = widths(L1), w2 = widths(L2), w3 = widths(L3);
  const x1 = CX - (w1[0] + w1[1]) / 2, x2 = CX - (w2[0] + w2[1]) / 2, x3 = CX - (w3[0] + w3[1]) / 2;
  const base = CY + FS * 0.08;             // where the cursor's tip rests: just past the full stop

  // whips: L1 leaves at 26, L2 lands 27.6 (a beat) and leaves at 46, L3 lands 49.2 and goes at 64
  const wOut = (a: number, g: number) => -1400 * in3(ramp(g, a, a + 4.5));
  const wIn = (a: number, g: number) => 1400 * (1 - out5(ramp(g, a - 1, a + 5)));
  const whipOut = (a: number) => wOut(a, f), whipIn = (a: number) => wIn(a, f);
  const speed = (fn: (g: number) => number) => Math.abs(fn(f + 0.5) - fn(f - 0.5));
  const vOut = (a: number) => speed((g) => wOut(a, g)), vIn = (a: number) => speed((g) => wIn(a, g));

  // ---------------------------------------------------------------- the cursor's path
  const end1 = { x: x1 + w1[0] + w1[1] + 26, y: base }, end2 = { x: x2 + w2[0] + w2[1] + 26, y: base };
  const pointAt = { x: x3 + w3[0] + w3[1] * 0.5, y: base + FS * 0.44 };   // tip just under the baseline
  let cur = { ...at(TIP0) }, cs = S, cglow = 0, cop = 1, crot = 0;
  const a1 = out3(ramp(f, 4, 17));
  cur = { x: lerp(at(TIP0).x, end1.x, a1), y: lerp(at(TIP0).y, end1.y, a1) - Math.sin(a1 * Math.PI) * 40 };
  cs = lerp(S, 0.6, out3(ramp(f, 4, 14)));
  if (f >= 27) {
    const a2 = out5(ramp(f, 27, 34));
    cur = { x: lerp(end1.x, end2.x, a2), y: end2.y };
  }
  if (f >= 30) cglow = clamp(ramp(f, 30, 34) - ramp(f, 44, 48));
  if (f >= 48) {
    const a3 = io3(ramp(f, 50, 60));                         // the dart: up, over and down onto "points."
    const from = { x: end2.x - 1300 * in3(ramp(f, 46, 50.5)) * 0, y: end2.y };
    cur = { x: lerp(from.x, pointAt.x, a3), y: lerp(from.y, pointAt.y, a3) - Math.sin(a3 * Math.PI) * 150 };
    crot = Math.sin(a3 * Math.PI) * -14;
  }
  if (f >= 64) {                                            // gone, off to the right
    const a4 = in3(ramp(f, 64, 70));
    cur = { x: lerp(pointAt.x, W + 260, a4), y: lerp(pointAt.y, pointAt.y - 220, a4) };
    cop = 1 - ramp(f, 68, 70);
  }
  const cvel = 0;

  // ---------------------------------------------------------------- "Anywhere." and the screens
  const any = ramp(f, 70.8, 76.8);
  const anyScale = lerp(1.32, 1, outExpo(any)) * lerp(1, 1.06, ramp(f, 72, 80)) * lerp(1, 2.9, in3(ramp(f, 80, 90)));
  const anyTrack = lerp(0.42, 0.015, out3(ramp(f, 70.8, 86)));
  const anyOp = ramp(f, 70.8, 72) * (1 - ramp(f, 81, 86));
  const heroT = out3(ramp(f, 78, 95));
  const heroZ = -9000 * (1 - heroT);

  return (
    <AbsoluteFill style={{ background: BG, overflow: "hidden" }}>
      <AbsoluteFill style={{ background: "radial-gradient(70% 90% at 50% 40%, rgba(40,48,40,0.35), transparent 70%)" }} />
      <Streaks f={f} on={ramp(f, 6, 14) * (1 - ramp(f, 76, 84))} />

      {/* s00's last picture, pushed on, handing over to the clean lockup */}
      {f < 9 && <Img src={staticFile("plates/s00_end.png")} style={{ position: "absolute", width: W, height: H,
        transform: `scale(${S})`, opacity: 1 - ramp(f, 1, 7) }} />}

      {/* the wordmark: knocked away to the right */}
      {f < 14 && (
        <MotionBlur id="word" x={speed((g) => 300 * out3(ramp(g, 4, 12))) * 0.45}
          style={{ position: "absolute", inset: 0, opacity: ramp(f, -1, 3) * (1 - ramp(f, 4, 9)) }}>
          <Img src={staticFile("logo-word.png")} style={{ position: "absolute", left: at(WORD).x + 300 * out3(ramp(f, 4, 12)),
            top: at(WORD).y, width: WORD.w * S, height: WORD.h * S, filter: WHITE }} />
        </MotionBlur>
      )}

      {/* line 1: written by the pointer */}
      {f < 28 && (
        <MotionBlur id="l1" x={vOut(23) * 0.3} style={{ position: "absolute", inset: 0,
          transform: `translateX(${whipOut(23)}px)` }}>
          <Line L={L1} x={x1} y={CY} reveal={f < 5 ? 0 : cur.x - x1 - 30 + (f >= 17 ? 2000 : 0)} />
          {f >= 13 && <Waveform frame={f} width={w1[1] * 0.86} height={70} color={DIM} level={ramp(f, 13, 17)} seed={3}
            style={{ left: x1 + w1[0] + w1[1] * 0.1, top: CY + FS * 0.48 }} />}
        </MotionBlur>
      )}

      {/* line 2: the answer, in Clack's warm voice */}
      {f >= 26 && f < 50 && (
        <MotionBlur id="l2" x={(vIn(27.6) + vOut(44.6)) * 0.3}
          style={{ position: "absolute", inset: 0, transform: `translateX(${whipIn(27.6) + whipOut(44.6)}px)` }}>
          <Line L={L2} x={x2} y={CY} colors={[INK, INK]} />
          {f >= 30 && <Waveform frame={f} width={w2[1] * 0.86} height={70} color={AMBER} level={ramp(f, 30, 34)} seed={8}
            style={{ left: x2 + w2[0] + w2[1] * 0.1, top: CY + FS * 0.48 }} />}
        </MotionBlur>
      )}

      {/* line 3: and the pointer points */}
      {f >= 48 && f < 72 && (
        <MotionBlur id="l3" x={vIn(49.2) * 0.3} y={0}
          style={{ position: "absolute", inset: 0, transform: `translateX(${whipIn(49.2)}px) scale(${lerp(1, 0.92, in3(ramp(f, 64, 71)))})`,
            transformOrigin: "50% 50%", opacity: 1 - ramp(f, 66, 71), filter: f > 64 ? `blur(${ramp(f, 64, 71) * 14}px)` : undefined }}>
          <Line L={L3} x={x3} y={CY} colors={[INK, `color-mix(in srgb, ${AMBER} ${Math.round(ramp(f, 58, 62) * 100)}%, ${INK})`]} />
        </MotionBlur>
      )}
      {/* the point: two rings off the tip */}
      {f >= 59 && f < 72 && [0, 3].map((d) => {
        const t = ramp(f, 59 + d, 68 + d);
        const r = lerp(8, 120, out3(t));
        return <div key={d} style={{ position: "absolute", left: pointAt.x - r, top: pointAt.y - r, width: 2 * r, height: 2 * r,
          borderRadius: "50%", border: `${lerp(5, 1, t)}px solid ${AMBER}`, opacity: (1 - t) * 0.9 }} />;
      })}

      {/* the screens */}
      {f >= 70 && (
        <AbsoluteFill style={{ perspective: P, perspectiveOrigin: "50% 50%" }}>
          {CARDS.map(([x, y, dz, rot, src], i) => {
            const z = heroZ + dz;
            if (z > P * 0.92) return null;
            const op = ramp(f, 78 + i * 0.6, 82 + i * 0.6) * (1 - ramp(z, P * 0.55, P * 0.9));
            const w = 1240, h = 775;
            return <Img key={i} src={staticFile(src)} style={{ position: "absolute", left: CX - w / 2, top: CY - h / 2, width: w, height: h,
              objectFit: "cover", borderRadius: 16, opacity: op, boxShadow: "0 30px 80px rgba(0,0,0,0.6)",
              transform: `translate3d(${x}px, ${y}px, ${z}px) rotateY(${rot}deg)` }} />;
          })}
          {(() => {
            const k = 1 - ramp(f, 86, 95);                   // window styling melts away as it fills the frame
            return <Img src={staticFile("plates/s02b_start.png")} style={{ position: "absolute", left: 0, top: 0, width: W, height: H,
              borderRadius: 26 * k, opacity: ramp(f, 77, 81), boxShadow: k > 0.01 ? `0 40px 120px rgba(0,0,0,${0.7 * k})` : undefined,
              transform: `translate3d(0px, 0px, ${heroZ}px)` }} />;
          })()}
        </AbsoluteFill>
      )}

      {/* "Anywhere." */}
      {f >= 70 && f < 89 && (
        <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", opacity: anyOp }}>
          <div style={{ fontFamily: "SF", fontWeight: 800, fontSize: 220, color: INK, letterSpacing: `${anyTrack}em`,
            transform: `scale(${anyScale})`, filter: `blur(${(1 - outExpo(any)) * 16 + ramp(f, 82, 88) * 10}px)`, textShadow: "0 0 80px rgba(0,0,0,0.85)",
            marginRight: `-${anyTrack}em` }}>Anywhere.</div>
        </AbsoluteFill>
      )}

      {/* the pointer, on top of everything */}
      {f < 70 && <Cursor x={cur.x} y={cur.y} s={cs} glow={cglow * (0.75 + 0.5 * Math.abs(Math.sin(f * 0.9)))} opacity={cop}
        blur={cvel} rot={crot} />}
    </AbsoluteFill>
  );
};
