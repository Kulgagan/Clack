import React from "react";
import { AbsoluteFill, useVideoConfig } from "remotion";
import { Lockup } from "./brand";

// What the station billboard shows once the train has passed (s00), at the billboard's own 2.39:1.
// The lockup takes 37.7 % of the width, as on the end card. Rendered as a 3840x1607 still for Blender
// (blender/assets/billboard_clack.png); Open starts from this exact picture at 1920x804.
export const BILLBOARD_BG = "#040504";
export const LOCKUP_FRAC = 0.377;

type LockupStyle = { cursor?: React.CSSProperties; word?: React.CSSProperties; style?: React.CSSProperties };

export const Billboard: React.FC = () => (
  <AbsoluteFill style={{ background: BILLBOARD_BG, justifyContent: "center", alignItems: "center" }}>
    <BillboardLockup />
  </AbsoluteFill>
);

// Sized from the frame width, so the 3840 still and the 1920 film frames agree exactly.
export const BillboardLockup: React.FC<LockupStyle> = (p) => {
  const { width } = useVideoConfig();
  return <Lockup width={width * LOCKUP_FRAC} {...p} />;
};
