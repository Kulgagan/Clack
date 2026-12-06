import React, { useEffect, useState } from "react";
import { continueRender, delayRender, staticFile } from "remotion";
import { noise } from "./anim";

// Fonts are loaded before the first frame is captured (FontFace API), so no frame renders in a fallback face.
let fontsReady: Promise<void> | null = null;
export const useFonts = () => {
  const [handle] = useState(() => delayRender("fonts"));
  useEffect(() => {
    if (!fontsReady) {
      const faces = [new FontFace("NY", `url(${staticFile("fonts/NewYork.ttf")})`, { weight: "1 1000" }),
                     new FontFace("SF", `url(${staticFile("fonts/SFNS.ttf")})`, { weight: "1 1000" })];
      fontsReady = Promise.all(faces.map((f) => f.load().then((ff) => { document.fonts.add(ff); }))).then(() => {});
    }
    fontsReady.then(() => continueRender(handle));
  }, [handle]);
};

let ctx: CanvasRenderingContext2D | null = null;
export const textWidth = (text: string, font: string) => {
  if (!ctx) ctx = document.createElement("canvas").getContext("2d");
  ctx!.font = font;
  return ctx!.measureText(text).width;
};

// Directional (horizontal / vertical) motion blur as an SVG Gaussian with separate x / y deviations.
export const MotionBlur: React.FC<{ id: string; x?: number; y?: number; style?: React.CSSProperties; children: React.ReactNode }> =
  ({ id, x = 0, y = 0, style, children }) => {
    const on = x > 0.05 || y > 0.05;
    return (
      <>
        {on && (
          <svg width="0" height="0" style={{ position: "absolute" }}>
            <defs>
              <filter id={id} x="-50%" y="-50%" width="200%" height="200%" colorInterpolationFilters="sRGB">
                <feGaussianBlur stdDeviation={`${Math.min(x, 300).toFixed(2)} ${Math.min(y, 300).toFixed(2)}`} />
              </filter>
            </defs>
          </svg>
        )}
        <div style={{ ...style, filter: [style?.filter, on ? `url(#${id})` : ""].filter(Boolean).join(" ") || undefined }}>
          {children}
        </div>
      </>
    );
  };

// A voice level meter: bars whose heights follow a deterministic, speech-like envelope.
export const Waveform: React.FC<{ frame: number; bars?: number; width: number; height: number; color: string;
  level?: number; seed?: number; style?: React.CSSProperties }> =
  ({ frame, bars = 32, width, height, color, level = 1, seed = 1, style }) => {
    const gap = width / bars;
    return (
      <div style={{ position: "absolute", width, height, ...style }}>
        {Array.from({ length: bars }, (_, i) => {
          const syll = 0.5 + 0.5 * noise(frame * 0.55 + seed * 13, seed);               // syllables
          const shape = Math.exp(-(((i - bars / 2) / (bars * 0.34)) ** 2));             // louder in the middle
          const jit = 0.55 + 0.45 * noise(frame * 1.7 + i * 2.3, seed + i);
          const h = Math.max(0.07, level * (0.18 + 0.82 * shape * syll * jit)) * height;
          return <div key={i} style={{ position: "absolute", left: i * gap + gap * 0.22, width: gap * 0.56,
            top: (height - h) / 2, height: h, borderRadius: gap, background: color }} />;
        })}
      </div>
    );
  };
