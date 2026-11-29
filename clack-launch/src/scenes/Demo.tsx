// Demo.tsx: scene 3, the hero demo, rebuilt from the real UI. You hold ⌃ ⌥ and ask; the buddy listens,
// wiggles when you let go, thinks, flies to the Export button and says where it is.
import {measureText} from '@remotion/layout-utils';
import React from 'react';
import {AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {EMBER, INK, SANS, SERIF, useFormat} from '../brand';
import {Buddy} from '../components/Buddy';
import {EditorWindow, Glass, Keycap, UserCursor} from '../components/DemoParts';
import {HALO, LockupSpace, LogoPart} from '../components/Logo';
import {Paper} from '../components/Paper';
import {Word} from '../components/Words';
import {BUDDY_K, cameraEnd, DEMO_HALO_SCALE, demoLayout, HALO_OVER_BUDDY} from '../layout';
import {DEMO, SCENES} from '../timeline';

const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;
const uiEase = Easing.bezier(0.2, 0.8, 0.2, 1); // the app's one UI ease-out
const ramp = (frame: number, a: number, b: number, easing = uiEase) =>
  interpolate(frame, [a, b], [0, 1], {...clamp, easing});

const QUESTION = ['“How', 'do', 'I', 'export', 'this', 'as', 'a', 'PDF?”'];
const ANSWER = "It's Export, right up here. Click it, then choose PDF.".split(' ');
const ANSWER_BREAK = 5; // 9:16 breaks after "here."

// ---------------------------------------------------------------------------
// screen-space pieces
// ---------------------------------------------------------------------------
const TopRow: React.FC<{readonly wide: boolean}> = ({wide}) => {
  const frame = useCurrentFrame();
  const L = demoLayout(wide ? 'wide' : 'tall').topRow;
  const keysIn = ramp(frame, DEMO.keysIn, DEMO.keysIn + 8);
  const down = ramp(frame, DEMO.keysDown - 1, DEMO.keysDown + 2) - ramp(frame, DEMO.keysUp, DEMO.keysUp + 3);
  const out = ramp(frame, DEMO.topRowOut, DEMO.topRowOut + 12, Easing.bezier(0.5, 0, 0.75, 0));
  const keySize = wide ? 84 : 96;
  const keys = (
    <div
      style={{
        display: 'flex',
        gap: 14,
        opacity: keysIn * (1 - out),
        filter: keysIn < 1 || out > 0 ? `blur(${(1 - keysIn) * 8 + out * 12}px)` : undefined,
      }}
    >
      <Keycap symbol="⌃" size={keySize} down={down} />
      <Keycap symbol="⌥" size={keySize} down={down} />
    </div>
  );
  const question = (
    <div style={{fontFamily: SERIF, fontSize: wide ? 56 : 52, color: INK, letterSpacing: '-0.01em', whiteSpace: 'nowrap'}}>
      {QUESTION.map((w, i) => (
        <Word
          key={`${w}-${String(i)}`}
          at={DEMO.questionStart + i * DEMO.questionStagger}
          inFrames={8}
          exitAt={DEMO.topRowOut}
          exitFrames={12}
        >
          {i < QUESTION.length - 1 ? `${w} ` : w}
        </Word>
      ))}
    </div>
  );
  return wide ? (
    <div
      style={{
        position: 'absolute',
        left: 0,
        right: 0,
        top: L.keys.y - keySize / 2,
        height: keySize,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 40,
      }}
    >
      {keys}
      {question}
    </div>
  ) : (
    <>
      <div style={{position: 'absolute', left: 0, right: 0, top: L.keys.y - keySize / 2, display: 'flex', justifyContent: 'center'}}>
        {keys}
      </div>
      <div style={{position: 'absolute', left: 0, right: 0, top: L.question.y - 34, display: 'flex', justifyContent: 'center'}}>
        {question}
      </div>
    </>
  );
};

const Caption: React.FC<{readonly wide: boolean}> = ({wide}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const L = demoLayout(wide ? 'wide' : 'tall').caption;
  const appear = ramp(frame, DEMO.captionIn, DEMO.captionIn + 7);
  const gone = ramp(frame, DEMO.haloIn - 8, DEMO.haloIn);
  const per = (DEMO.captionSpeakEnd - DEMO.captionSpeakStart) / ANSWER.length;
  const breathe = 0.5 - 0.5 * Math.cos((2 * Math.PI * frame) / (1.4 * fps));
  const fontSize = wide ? 38 : 44;
  return (
    <div
      style={{
        position: 'absolute',
        left: 0,
        right: 0,
        bottom: (wide ? 1080 : 1920) - L.bottom,
        display: 'flex',
        justifyContent: 'center',
        opacity: appear * (1 - gone),
        translate: `0px ${8 * (1 - appear)}px`,
      }}
    >
      <Glass radius={wide ? 34 : 32} style={{position: 'relative', padding: wide ? '22px 46px 22px 80px' : '22px 40px 22px 74px'}}>
        <div
          style={{
            position: 'absolute',
            left: wide ? 36 : 32,
            top: 22 + fontSize * 0.56 - 7,
            width: 14,
            height: 14,
            borderRadius: '50%',
            background: EMBER,
            boxShadow: `0 0 ${6 + 4 * breathe}px rgba(255,90,54,${0.55 + 0.25 * breathe})`,
          }}
        />
        <div style={{position: 'relative', fontFamily: SERIF, fontSize, lineHeight: 1.12, color: INK, textAlign: 'left', whiteSpace: 'nowrap'}}>
          {ANSWER.map((w, i) => {
            const said = frame >= DEMO.captionSpeakStart + i * per;
            return (
              <React.Fragment key={`${w}-${String(i)}`}>
                <span style={{color: said ? INK : 'rgba(17,17,17,0.42)'}}>
                  {i < ANSWER.length - 1 && !(i === ANSWER_BREAK - 1 && !wide) ? `${w} ` : w}
                </span>
                {/* the 9:16 caption is two lines, as CaptionPager pages a sentence that is too wide */}
                {i === ANSWER_BREAK - 1 && !wide ? <br /> : null}
              </React.Fragment>
            );
          })}
        </div>
      </Glass>
    </div>
  );
};

// ---------------------------------------------------------------------------
// the scene
// ---------------------------------------------------------------------------
export const Demo: React.FC = () => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();
  const format = useFormat();
  const wide = format === 'wide';
  const L = demoLayout(format);
  const cam = cameraEnd(format);

  // the camera pushes in on the Export corner
  const c = ramp(frame, DEMO.cameraStart, DEMO.cameraEnd, Easing.bezier(0.45, 0, 0.2, 1));
  const camScale = 1 + (cam.scale - 1) * c;

  // the user's cursor drifts a little while they look at the poster; the buddy follows it on a spring
  const cursorAt = (f: number) => {
    const p = ramp(f, 14, 46, Easing.bezier(0.45, 0, 0.25, 1));
    return {x: L.cursorFrom.x + (L.cursorTo.x - L.cursorFrom.x) * p, y: L.cursorFrom.y + (L.cursorTo.y - L.cursorFrom.y) * p};
  };
  const cursor = cursorAt(frame);
  const lag = cursorAt(frame - 4);
  const follow = {x: lag.x + 18 * BUDDY_K, y: lag.y + 18 * BUDDY_K};

  // the flight to Export: BuddyPanel's curved path, ease-in-out
  const start = {x: L.cursorTo.x + 18 * BUDDY_K, y: L.cursorTo.y + 18 * BUDDY_K};
  const dx = L.target.x - start.x;
  const dy = L.target.y - start.y;
  const dist = Math.hypot(dx, dy);
  const bend = Math.min(140 * BUDDY_K, dist * 0.22);
  const ctrl = {x: start.x + dx / 2 + (-dy / dist) * bend, y: start.y + dy / 2 + (dx / dist) * bend};
  const kf = interpolate(frame, [DEMO.flyStart, DEMO.flyStart + DEMO.flyFrames], [0, 1], clamp);
  const e = kf < 0.5 ? 2 * kf * kf : 1 - Math.pow(-2 * kf + 2, 2) / 2;
  const a = 1 - e;
  const buddy =
    frame < DEMO.flyStart
      ? follow
      : {x: a * a * start.x + 2 * a * e * ctrl.x + e * e * L.target.x, y: a * a * start.y + 2 * a * e * ctrl.y + e * e * L.target.y};

  // buddy states
  const listening = ramp(frame, DEMO.keysDown, DEMO.keysDown + 9) - ramp(frame, DEMO.keysUp, DEMO.keysUp + 10);
  const speakEnd = DEMO.captionSpeakEnd + 10;
  const speakingGlow = ramp(frame, DEMO.labelIn, DEMO.labelIn + 9) - ramp(frame, speakEnd, speakEnd + 10);
  const talking = frame >= DEMO.questionStart && frame < DEMO.questionStart + QUESTION.length * DEMO.questionStagger + 6;
  const voice = talking ? Math.min(1, Math.max(0, 0.5 + 0.45 * Math.sin(frame * 1.3) * Math.sin(frame * 0.41 + 1))) : 0.05;
  const thinking = ramp(frame, DEMO.thinkStart, DEMO.thinkStart + 4) - ramp(frame, DEMO.flyStart, DEMO.flyStart + 4);

  // the bubble by the cursor: "Listening...", then "Transcribing..."
  const bubbleFont = 24;
  const bubbleW = (text: string) =>
    Math.ceil(measureText({text, fontFamily: SANS, fontSize: bubbleFont, fontWeight: 500}).width) + 52;
  const swap = ramp(frame, DEMO.keysUp, DEMO.keysUp + 5);
  const bw = bubbleW('Listening...') + (bubbleW('Transcribing...') - bubbleW('Listening...')) * swap;
  const bubbleOpacity = ramp(frame, DEMO.bubbleIn, DEMO.bubbleIn + 5) - ramp(frame, DEMO.bubbleOut, DEMO.bubbleOut + 6);

  // the halo settles on the buddy, then becomes the portal into the proof points
  const haloIn = ramp(frame, DEMO.haloIn, DEMO.haloIn + 8);
  const haloDrop = spring({frame: frame - DEMO.haloIn, fps, config: {damping: 200}, durationInFrames: 14});
  const haloS = DEMO_HALO_SCALE * cam.scale;
  const haloPos = {
    x: (L.target.x + HALO_OVER_BUDDY.x) * cam.scale + cam.tx,
    y: (L.target.y + HALO_OVER_BUDDY.y) * cam.scale + cam.ty,
  };

  // while the next halo opens, this scene sinks back a little
  const sink = interpolate(frame, [DEMO.portalOut, SCENES.demo.duration], [0, 1], {
    ...clamp,
    easing: Easing.bezier(0.4, 0, 0.6, 1),
  });

  return (
    <AbsoluteFill>
      <Paper />
      <AbsoluteFill style={{scale: String(1 - 0.035 * sink), filter: sink > 0.01 ? `blur(${3 * sink}px)` : undefined}}>
        {/* world: the screen the user is working on */}
        <div
          style={{
            position: 'absolute',
            left: 0,
            top: 0,
            width,
            height,
            transformOrigin: '0px 0px',
            translate: `${cam.tx * c}px ${cam.ty * c}px`,
            scale: String(camScale),
          }}
        >
          <EditorWindow x={L.win.x} y={L.win.y} w={L.win.w} h={L.win.h} sidebar={wide} posterScale={wide ? 1 : 1.12} />
          <UserCursor x={cursor.x} y={cursor.y} height={42} />
          {bubbleOpacity > 0 ? (
            <Glass
              radius={28}
              style={{
                left: cursor.x,
                top: cursor.y - 10 * BUDDY_K - 56,
                width: bw,
                height: 56,
                overflow: 'hidden',
                opacity: bubbleOpacity,
              }}
            >
              {['Listening...', 'Transcribing...'].map((text, i) => (
                <div
                  key={text}
                  style={{
                    position: 'absolute',
                    left: 26,
                    top: 0,
                    lineHeight: '56px',
                    fontFamily: SANS,
                    fontWeight: 500,
                    fontSize: bubbleFont,
                    color: INK,
                    whiteSpace: 'nowrap',
                    opacity: i === 0 ? 1 - swap : swap,
                  }}
                >
                  {text}
                </div>
              ))}
            </Glass>
          ) : null}
          <Buddy
            x={buddy.x}
            y={buddy.y}
            k={BUDDY_K}
            glow={Math.max(listening, speakingGlow)}
            speaking={frame >= DEMO.labelIn ? 1 : 0}
            voice={voice}
            thinking={thinking}
            celebrateAt={DEMO.keysUp}
            label="Export"
            labelOpacity={ramp(frame, DEMO.labelIn, DEMO.labelIn + 6)}
          />
        </div>

        <TopRow wide={wide} />
        <Caption wide={wide} />

        {/* the logo's halo, cut from the lockup like everywhere else */}
        {haloIn > 0 && frame < DEMO.portalOut ? (
          <LockupSpace x={haloPos.x} y={haloPos.y - 26 * (1 - haloDrop)} scale={haloS} anchor={{x: HALO.cx, y: HALO.cy}}>
            <LogoPart
              part="halo"
              scale={haloS}
              style={{opacity: haloIn, filter: haloIn < 1 ? `blur(${(1 - haloIn) * 6}px)` : undefined}}
            />
          </LockupSpace>
        ) : null}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
