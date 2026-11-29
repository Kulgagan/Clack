// timeline.ts: every timing in the Clack launch film, in frames at 30 fps.
// Both cuts (16:9 and 9:16) read from here, so they always stay in sync.
// Scene beats are relative to the scene's own `from`; audio cues are absolute frames.

export const FPS = 30;
export const DURATION = 900; // 30.0 s

// ---------------------------------------------------------------------------
// Scenes. They overlap where a halo portal hands one scene to the next.
// ---------------------------------------------------------------------------
export const SCENES = {
  hook: {from: 0, duration: 100}, //    0.0 – 3.3 s
  reveal: {from: 84, duration: 132}, //  2.8 – 7.2 s (starts under the hook's exit)
  demo: {from: 186, duration: 380}, //   6.2 – 18.9 s
  proof: {from: 536, duration: 210}, // 17.9 – 24.9 s
  end: {from: 716, duration: 184}, //   23.9 – 30.0 s
} as const;

// The logo's halo lifts off, turns to face the viewer and opens into the next scene.
export const PORTALS = {
  toDemo: {from: 186, duration: 30},
  toProof: {from: 536, duration: 30},
  toEnd: {from: 716, duration: 30},
} as const;

// ---------------------------------------------------------------------------
// 1. Hook (relative to SCENES.hook.from)
// ---------------------------------------------------------------------------
export const HOOK = {
  driftEnd: 100, // slow push-in on the type, the whole scene
  line1Start: 3, // first word starts resolving on frame 3
  line2Start: 34,
  wordStagger: 4,
  wordIn: 10, // per-word blur 10 px -> 0
  exitStart: 82, // words blur out as the halo cursor glides in
  exitDuration: 14,
} as const;

// ---------------------------------------------------------------------------
// 2. Reveal (relative to SCENES.reveal.from)
// ---------------------------------------------------------------------------
export const REVEAL = {
  glideStart: 0, // halo cursor glides in (spring picked in the Motion Lab)
  glideFrames: 34,
  pulse: 30, // halo pulse on arrival
  wordStart: 38, // wordmark resolves beside it
  wordIn: 20,
  holdUntil: 102, // then the halo opens into the demo (PORTALS.toDemo)
} as const;

// ---------------------------------------------------------------------------
// 3. Hero demo (relative to SCENES.demo.from)
// ---------------------------------------------------------------------------
export const DEMO = {
  portalIn: 30,
  keysIn: 34, // keycaps ⌃ ⌥ appear
  keysDown: 48, // keys pressed: click, buddy starts listening
  bubbleIn: 50, // "Listening..." by the cursor
  questionStart: 56, // the spoken question, word by word
  questionStagger: 5,
  keysUp: 128, // let go: buddy wiggles and sparks, bubble says "Transcribing..."
  bubbleOut: 146,
  thinkStart: 146, // dots + outline spinner
  topRowOut: 150, // keycaps and question leave
  cameraStart: 160, // push in toward the toolbar
  cameraEnd: 210,
  flyStart: 176, // buddy flies to Export (18 f, as BuddyPanel's distance formula)
  flyFrames: 18,
  labelIn: 194, // "Export" label on arrival, speaking glow on
  captionIn: 200,
  captionSpeakStart: 206, // words brighten as they are said
  captionSpeakEnd: 280,
  haloIn: 334, // the halo settles over the buddy...
  portalOut: 350, // ...and opens into the proof points (PORTALS.toProof)
} as const;

// ---------------------------------------------------------------------------
// 4. Proof points (relative to SCENES.proof.from)
// ---------------------------------------------------------------------------
export const PROOF = {
  // each beat: cursor press + halo pulse, then the line resolves. Beat 1 waits for the portal to open
  // far enough that the cursor's glide out of the old halo is seen.
  beats: [40, 92, 144],
  firstGlide: 18, // the cursor leaves the halo that opened this scene and glides to line 1
  glide: 16, // then glides down to each next line, arriving on the beat
  lineDelay: 2,
  wordStagger: 3,
  wordIn: 9,
  lineOut: 8, // frames before the next beat that the earlier lines start to dim
  portalOut: 180, // PORTALS.toEnd
} as const;

// ---------------------------------------------------------------------------
// 5. End card (relative to SCENES.end.from). Restages assets/clack-logo-animation.mp4:
// the wordmark first, then the haloed cursor slides in and clacks into the lockup.
// ---------------------------------------------------------------------------
export const END = {
  wordIn: 30,
  wordInFrames: 16,
  clack: 64, // the press: arrow squashes, wordmark nudges, click + logo sting (the glide is timed back from it)
  taglineIn: 74,
  linkIn: 88,
  // holds from ~100 to 184: 2.8 s of finished end card
} as const;

// ---------------------------------------------------------------------------
// Audio cues (absolute frames). Each is its own clip on its own track.
// ---------------------------------------------------------------------------
export const STING_HIT_IN_FILE = 52; // loudest frame of clack-logo-animation-sound.mp4

export const AUDIO = {
  musicFadeIn: 30,
  musicFadeOut: 40,
  clicks: [
    SCENES.demo.from + DEMO.keysDown,
    SCENES.proof.from + PROOF.beats[0],
    SCENES.proof.from + PROOF.beats[1],
    SCENES.proof.from + PROOF.beats[2],
    SCENES.end.from + END.clack,
  ],
  whooshes: [PORTALS.toDemo.from, PORTALS.toProof.from, PORTALS.toEnd.from],
  whooshDelay: 12, // frames after a portal begins: the whoosh peaks as the halo sweeps open
  whooshVolume: 0.15, // its peak sits about 6 dB over the music bed
  sting: SCENES.end.from + END.clack - STING_HIT_IN_FILE,
  stingVolume: 0.3,
} as const;
