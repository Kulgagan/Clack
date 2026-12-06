import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { BEAT, clamp, in2, in3, lerp, noise, out3, out5, outExpo, ramp, settle } from "./anim";
import { inkBox, MotionBlur, useFonts } from "./fx";

// Transparent overlays (RGBA PNG sequences) that post/assemble.py lays over the 3D shots, under the film grade.
const W = 1920, H = 804;
const INK = "#eeeae2", AMBER = "#f3b56a";

// ------------------------------------------------------------------ "No signal." (over the s03w -> s04 cut)
// 18 frames from film 13.71 s: the Wi-Fi icon has just emptied, the music has tape-stopped.
export const NOSIGNAL_FRAMES = 18;
const SLICES = 9;
export const NoSignal: React.FC = () => {
  useFonts();
  const f = useCurrentFrame();
  const inT = ramp(f, 0, 3), outT = ramp(f, 12, 17);
  const on = inT * (1 - outT);
  const glitch = (1 - inT) + outT + (f === 6 || f === 9 ? 0.6 : 0);     // tearing, strongest in and out
  const flick = f === 1 || f === 14 || f === 16 ? 0.25 : 1;
  const scrim = 0.62 * on;
  const word = (dx: number, color: string, blend: React.CSSProperties["mixBlendMode"], extra: React.CSSProperties = {}) => (
    <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "center", justifyContent: "center",
      transform: `translateX(${dx}px)`, mixBlendMode: blend, ...extra }}>
      <div style={{ fontFamily: "SF", fontWeight: 650, fontSize: 132, letterSpacing: "-0.01em", color }}>No signal.</div>
    </div>
  );
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ background: `rgba(0,0,0,${scrim})` }} />
      {on > 0.01 && Array.from({ length: SLICES }, (_, i) => {
        const y0 = (i / SLICES) * 100, y1 = ((i + 1) / SLICES) * 100;
        const dx = glitch * 160 * noise(i * 3.7 + f * 1.9, 4);
        const split = 4 + glitch * 22;
        return (
          <div key={i} style={{ position: "absolute", inset: 0, clipPath: `inset(${y0}% 0 ${100 - y1}% 0)`,
            transform: `translateX(${dx}px)`, opacity: on * flick }}>
            {word(-split, "rgba(255,40,40,0.9)", "plus-lighter")}
            {word(split, "rgba(40,200,255,0.9)", "plus-lighter")}
            {word(0, INK, "normal")}
          </div>
        );
      })}
      {/* a few hard scan bars */}
      {glitch > 0.3 && [0.22, 0.57, 0.81].map((y, i) => (
        <div key={i} style={{ position: "absolute", left: 0, right: 0, top: `${(y + 0.06 * noise(f * 2.1 + i, 9)) * 100}%`,
          height: 3 + 6 * Math.abs(noise(f + i * 5, 2)), background: "rgba(230,240,235,0.35)", opacity: glitch }} />
      ))}
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------ key hints
const Keycap: React.FC<{ label: string; w?: number; press: number; pop: number }> = ({ label, w = 92, press, pop }) => (
  <div style={{ position: "relative", width: w, height: 92, transform: `scale(${pop}) translateY(${press * 6}px)` }}>
    <div style={{ position: "absolute", inset: 0, top: 6, borderRadius: 18, background: "rgba(0,0,0,0.55)" }} />
    <div style={{ position: "absolute", inset: 0, bottom: 6 - press * 5, borderRadius: 18,
      background: `linear-gradient(180deg, rgba(255,255,255,${0.20 + press * 0.12}), rgba(255,255,255,0.10))`,
      border: "1.5px solid rgba(255,255,255,0.45)", backdropFilter: "blur(8px)",
      boxShadow: press > 0.5 ? `0 0 34px rgba(243,181,106,${0.55 * press})` : "none",
      display: "flex", alignItems: "center", justifyContent: "center",
      fontFamily: "SF", fontWeight: 500, fontSize: label.length > 1 ? 34 : 46, color: INK }}>{label}</div>
  </div>
);

const KeyHint: React.FC<{ keys: string[]; verb: string; pressAt: number; releaseAt?: number; outAt: number;
  pos: React.CSSProperties }> = ({ keys, verb, pressAt, releaseAt = 1e9, outAt, pos }) => {
  useFonts();
  const f = useCurrentFrame();
  const press = clamp(ramp(f, pressAt - 1.5, pressAt + 0.5) - ramp(f, releaseAt, releaseAt + 2));
  const gone = out3(ramp(f, outAt, outAt + 7));
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", display: "flex", alignItems: "center", gap: 18, ...pos,
        opacity: 1 - gone, transform: `translateY(${gone * -14}px)`, filter: gone > 0 ? `blur(${gone * 8}px)` : undefined }}>
        <div style={{ fontFamily: "SF", fontWeight: 500, fontSize: 30, letterSpacing: "0.14em", color: "rgba(238,234,226,0.75)",
          textTransform: "uppercase", marginRight: 6, opacity: ramp(f, 0, 6), transform: `translateX(${(1 - out3(ramp(f, 0, 8))) * -30}px)` }}>Hold</div>
        {keys.map((k, i) => <Keycap key={k} label={k} w={k.length > 1 ? 110 : 92} press={press}
          pop={settle(ramp(f, 2 + i * 2.5, 14 + i * 2.5) * 1.6)} />)}
        <div style={{ width: 2, height: 54, background: "rgba(238,234,226,0.35)", margin: "0 10px",
          transform: `scaleY(${out3(ramp(f, pressAt, pressAt + 6))})` }} />
        <div style={{ overflow: "hidden" }}>
          <div style={{ fontFamily: "NY", fontSize: 56, color: INK, whiteSpace: "nowrap",
            transform: `translateY(${(1 - out5(ramp(f, pressAt + 1, pressAt + 9))) * 70}px)` }}>{verb}</div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

// s04, 54 frames from film 15.6 s: the left hand presses control + option at 16.02 s
export const KEYS_ASK_FRAMES = 54;
export const KeysAsk: React.FC = () =>
  <KeyHint keys={["⌃", "⌥"]} verb="and ask." pressAt={10} outAt={46} pos={{ left: 110, top: 86 }} />;
// s06, 60 frames from film 29.1 s: fn + control go down at 29.46 s (and stay down while dictating)
export const KEYS_DICTATE_FRAMES = 60;
export const KeysDictate: React.FC = () =>
  <KeyHint keys={["fn", "⌃"]} verb="and speak." pressAt={8.6} outAt={52} pos={{ left: 110, top: 86 }} />;

// ------------------------------------------------------------------ the drop (over s08, film 39.0-43.5 s)
// On the bars after the tunnel exit: "No Wi-Fi." / "No cloud." / "Everything runs on your Mac." / "Free." "Private."
// Then the cut to s09 (the express out of a tunnel) and, when it has gone, "Offline." (below).
export const DROP_FRAMES = 108;
const B = 21.6;                            // half a bar (frames)
const Slam: React.FC<{ f: number; at: number; children: React.ReactNode; style?: React.CSSProperties; from?: number }> =
  ({ f, at, children, style, from = 1.3 }) => {
    const t = ramp(f, at, at + 6);
    if (f < at) return null;
    return <div style={{ transform: `scale(${lerp(from, 1, outExpo(t))})`, transformOrigin: "0% 50%",
      filter: t < 1 ? `blur(${(1 - outExpo(t)) * 14}px)` : undefined, opacity: ramp(f, at, at + 1.5), ...style }}>{children}</div>;
  };

const Glyph: React.FC<{ f: number; at: number; kind: "wifi" | "cloud" }> = ({ f, at, kind }) => {
  const draw = out3(ramp(f, at, at + 8)), slash = out3(ramp(f, at + 6, at + 11));
  const L = 260;
  return (
    <svg width="132" height="132" viewBox="0 0 100 100" style={{ overflow: "visible" }}>
      <g fill="none" stroke={INK} strokeWidth="6" strokeLinecap="round" strokeDasharray={L} strokeDashoffset={L * (1 - draw)}>
        {kind === "wifi" ? <>
          <path d="M14 42 Q50 8 86 42" /><path d="M27 56 Q50 34 73 56" /><path d="M40 70 Q50 61 60 70" />
          <circle cx="50" cy="82" r="2.5" fill={INK} />
        </> : <path d="M28 74 H72 A16 16 0 0 0 70 42 A22 22 0 0 0 28 46 A14 14 0 0 0 28 74 Z" />}
      </g>
      <line x1="16" y1="16" x2={16 + 70 * slash} y2={16 + 70 * slash} stroke={AMBER} strokeWidth="7" strokeLinecap="round" />
    </svg>
  );
};

export const Drop: React.FC = () => {
  useFonts();
  const f = useCurrentFrame();
  const big = { fontFamily: "SF", fontWeight: 760, fontSize: 150, color: INK, letterSpacing: "-0.025em", lineHeight: 1 } as const;
  const serif = { fontFamily: "NY", fontWeight: 400, fontSize: 150, color: INK, lineHeight: 1 } as const;
  const scrim = 0.5 * ramp(f, 0, 3);
  // section 1: two negatives, a half bar each
  const s1 = f < 2 * B + 1, s1x = (g: number) => -1500 * in3(ramp(g, 2 * B - 3, 2 * B + 1));
  const sw = f >= B - 2 && f < B + 3 ? 1 : 0;                // the swap blurs
  // section 2: "Everything runs on your Mac." word by word on the eighth notes
  const words = ["Everything", "runs", "on", "your"];
  const s2 = f >= 2 * B && f < 4 * B + 1, s2x = (g: number) => -1500 * in3(ramp(g, 4 * B - 3, 4 * B + 1));
  // section 3: Free. Private. (on beats 1 and 2 of the last bar; the cut to s09 on beat 3)
  const s3 = f >= 4 * B;
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ background: `linear-gradient(90deg, rgba(0,0,0,${scrim * 1.25}) 0%, rgba(0,0,0,${scrim * 0.8}) 55%, rgba(0,0,0,${scrim * 0.35}) 100%)` }} />
      {s1 && (
        <MotionBlur id="s1" x={Math.abs(s1x(f + 0.5) - s1x(f - 0.5)) * 0.3 + sw * 16} style={{ position: "absolute", left: 150, top: 0,
          height: H, display: "flex", alignItems: "center", gap: 46, transform: `translateX(${s1x(f)}px)` }}>
          {f < B ? <><Glyph f={f} at={0} kind="wifi" /><Slam f={f} at={0}><div style={big}>No Wi‑Fi.</div></Slam></>
                 : <><Glyph f={f} at={B} kind="cloud" /><Slam f={f} at={B}><div style={big}>No cloud.</div></Slam></>}
        </MotionBlur>
      )}
      {s2 && (
        <MotionBlur id="s2" x={Math.abs(s2x(f + 0.5) - s2x(f - 0.5)) * 0.3} style={{ position: "absolute", left: 150, top: H / 2 - 150,
          transform: `translateX(${s2x(f)}px)` }}>
          <div style={{ display: "flex", gap: 30, alignItems: "baseline", height: 120 }}>
            {words.map((w, i) => <Slam key={w} f={f} at={2 * B + 1 + i * 5.4} from={1.15}><div style={{ ...big, fontSize: 96 }}>{w}</div></Slam>)}
          </div>
          <Slam f={f} at={3 * B + 0.4} from={1.4}>
            <div style={{ ...serif, fontSize: 196, marginTop: 6 }}>Mac.</div>
          </Slam>
          <div style={{ height: 3, width: 420 * out3(ramp(f, 3 * B + 3, 3 * B + 12)), background: AMBER, marginTop: 14, borderRadius: 2 }} />
        </MotionBlur>
      )}
      {s3 && (
        <div style={{ position: "absolute", left: 150, top: H / 2 - 190 }}>
          <Slam f={f} at={4 * B}><div style={{ ...big, fontSize: 124 }}>Free.</div></Slam>
          <Slam f={f} at={4 * B + BEAT}><div style={{ ...big, fontSize: 124, marginTop: 8 }}>Private.</div></Slam>
        </div>
      )}
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------ "Offline." (over s09, film 46.21-47.58 s)
// When the express has gone: black everywhere but the letters, through which the rain, the portal's light and
// the town show; dead centre of the picture (the letters' ink box is centred, not the text's em box). It grows a
// little, then the letters close to black and the end card begins in black.
export const OFFLINE_FRAMES = 33;
const KO = { family: "SF", weight: 800, size: 330, spacing: -8 };
// ink box of "Offline." in this face at this size (measured from the rendered frame: post/check_centre.py)
const KO_DX = 0.5, KO_DY = -1.5;          // residual of the canvas metrics against the rendered ink (antialiased edges)
export const Offline: React.FC = () => {
  const ready = useFonts();
  const f = useCurrentFrame();
  const box = React.useMemo(() => inkBox("Offline.", `${KO.weight} ${KO.size}px ${KO.family}`, KO.spacing), [ready]);
  const cx = W / 2, cy = H / 2;
  // baseline so that the ink box is centred vertically; anchor so that it is centred horizontally
  const baseY = cy + (box.ascent - box.descent) / 2 + KO_DY;
  const startX = cx - (box.left + box.right) / 2 + KO_DX;
  const t = ramp(f, 0, 5.8);
  const grow = lerp(1.18, 1, outExpo(t)) * lerp(1, 1.08, ramp(f, 5.8, OFFLINE_FRAMES));
  const xf = `translate(${cx} ${cy}) scale(${grow}) translate(${-cx} ${-cy})`;
  const close = in2(ramp(f, 21, 31));                    // the letters close to black: into the end card
  const word = (props: React.SVGProps<SVGTextElement>) => (
    <text x={startX} y={baseY} fontFamily={KO.family} fontWeight={KO.weight} fontSize={KO.size} letterSpacing={KO.spacing}
      transform={xf} {...props}>Offline.</text>
  );
  return (
    <AbsoluteFill>
      <svg width={W} height={H} style={{ position: "absolute" }}>
        <defs>
          <mask id="knock" maskUnits="userSpaceOnUse" x="0" y="0" width={W} height={H}>
            <rect width={W} height={H} fill="white" />
            {word({ fill: "black" })}
          </mask>
        </defs>
        <rect width={W} height={H} fill="#050605" mask="url(#knock)" opacity={ramp(f, 0, 1.3)} />
      </svg>
      {/* a faint veil in the letters and a hairline rim round their outside edge (a dilated mask, not a stroke,
          so a glyph's overlapping contours draw no lines inside it) */}
      <svg width={W} height={H} style={{ position: "absolute", opacity: ramp(f, 0.8, 4.8) * (1 - close) }}>
        <defs>
          <filter id="rim" x="-10%" y="-30%" width="120%" height="160%" colorInterpolationFilters="sRGB">
            <feMorphology in="SourceAlpha" operator="dilate" radius="1.4" result="d" />
            <feComposite in="d" in2="SourceAlpha" operator="out" result="edge" />
            <feFlood floodColor={INK} />
            <feComposite in2="edge" operator="in" />
          </filter>
        </defs>
        {word({ fill: INK, opacity: 0.1 })}
        {word({ fill: "white", opacity: 0.55, filter: "url(#rim)" })}
      </svg>
      <AbsoluteFill style={{ background: "#050605", opacity: close }} />
    </AbsoluteFill>
  );
};
