import React from "react";
import { Img, staticFile } from "remotion";

// Clack's lockup as on the dark end card (screens/endcard.html): the cursor left of the wordmark, both white.
// Native layout in end-card pixels: lockup 723.2 x 227.25, cursor at (0, 0) 165.6 x 226.35,
// wordmark at (215.6, 72) 507.6 x 155.25.
export const LOCKUP_W = 723.2, LOCKUP_H = 227.25;
export const WHITE = "invert(1) brightness(0.96) sepia(0.06)";

export const fontFaces = `
@font-face { font-family: "NY"; src: url("${staticFile("fonts/NewYork.ttf")}") format("truetype"); font-weight: 1 1000; }
@font-face { font-family: "SF"; src: url("${staticFile("fonts/SFNS.ttf")}") format("truetype"); font-weight: 1 1000; }
`;
export const Fonts: React.FC = () => <style>{fontFaces}</style>;

export const Lockup: React.FC<{
  width: number;                 // rendered width of the whole lockup in px
  cursor?: React.CSSProperties;  // extra style for the cursor (motion)
  word?: React.CSSProperties;    // extra style for the wordmark
  style?: React.CSSProperties;
}> = ({ width, cursor, word, style }) => {
  const k = width / LOCKUP_W;
  return (
    <div style={{ position: "relative", width, height: LOCKUP_H * k, ...style }}>
      <Img src={staticFile("logo-word.png")} style={{ position: "absolute", left: 215.6 * k, top: 72 * k,
        width: 507.6 * k, height: 155.25 * k, filter: WHITE, ...word }} />
      <Img src={staticFile("logo-cursor.png")} style={{ position: "absolute", left: 0, top: 0, width: 165.6 * k,
        height: 226.35 * k, filter: WHITE, transformOrigin: "50% 100%", ...cursor }} />
    </div>
  );
};
