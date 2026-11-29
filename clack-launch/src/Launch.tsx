// Launch.tsx: the whole film. Both cuts render this; layouts switch on the composition's shape.
import { Audio } from "@remotion/media";
import React from "react";
import {
  AbsoluteFill,
  interpolate,
  Sequence,
  staticFile,
  Track,
} from "remotion";
import { useFormat } from "./brand";
import { Grain, Paper } from "./components/Paper";
import { Portal } from "./components/Portal";
import { demoHalo, proofHalo, revealHalo } from "./layout";
import { Demo } from "./scenes/Demo";
import { End } from "./scenes/End";
import { Hook } from "./scenes/Hook";
import { Proof } from "./scenes/Proof";
import { Reveal } from "./scenes/Reveal";
import { AUDIO, DURATION, PORTALS, SCENES } from "./timeline";

export type LaunchProps = {
  readonly withMusic: boolean; // false: sound effects only
};

export const Launch: React.FC<LaunchProps> = ({ withMusic }) => {
  const format = useFormat();
  return (
    <AbsoluteFill>
      {/* the sheet the opening plays on; later scenes bring their own paper through the halo */}
      <Paper />

      <Sequence
        name="1 Hook"
        from={SCENES.hook.from}
        durationInFrames={SCENES.hook.duration}
      >
        <Hook />
      </Sequence>

      <Sequence
        name="2 Reveal"
        from={SCENES.reveal.from}
        durationInFrames={SCENES.reveal.duration}
      >
        <Reveal />
      </Sequence>

      <Sequence
        name="3 Demo"
        from={SCENES.demo.from}
        durationInFrames={SCENES.demo.duration}
      >
        <Portal start={revealHalo(format)} duration={PORTALS.toDemo.duration}>
          <Demo />
        </Portal>
      </Sequence>

      <Sequence
        name="4 Proof"
        from={SCENES.proof.from}
        durationInFrames={SCENES.proof.duration}
      >
        <Portal start={demoHalo(format)} duration={PORTALS.toProof.duration}>
          <Proof />
        </Portal>
      </Sequence>

      <Sequence
        name="5 End card"
        from={SCENES.end.from}
        durationInFrames={SCENES.end.duration}
      >
        <Portal start={proofHalo(format)} duration={PORTALS.toEnd.duration}>
          <End />
        </Portal>
      </Sequence>

      <Grain />

      {/* ---------- sound: one track per kind ---------- */}
      <Track name="Clicks" durationInFrames={DURATION}>
        <Audio
          name="Click: ⌃ ⌥ pressed"
          src={staticFile("audio/click.mp3")}
          from={AUDIO.clicks[0]}
          volume={0.5}
        />
        <Audio
          name="Click: proof 1"
          src={staticFile("audio/click.mp3")}
          from={AUDIO.clicks[1]}
          volume={0.5}
        />
        <Audio
          name="Click: proof 2"
          src={staticFile("audio/click.mp3")}
          from={AUDIO.clicks[2]}
          volume={0.5}
        />
        <Audio
          name="Click: proof 3"
          src={staticFile("audio/click.mp3")}
          from={AUDIO.clicks[3]}
          volume={0.5}
        />
        <Audio
          name="Click: the clack"
          src={staticFile("audio/click.mp3")}
          from={AUDIO.clicks[4]}
          volume={0.5}
        />
      </Track>

      <Track name="Logo sting" durationInFrames={DURATION}>
        {/* the sound of the owner's own logo animation; its hit (file frame 52) lands on the clack */}
        <Audio
          name="Logo sting"
          src={staticFile("assets/clack-logo-animation-sound.mp4")}
          from={AUDIO.sting}
          volume={AUDIO.stingVolume}
        />
      </Track>

      <Track name="Whooshes" durationInFrames={DURATION}>
        <Audio
          name="Whoosh: halo opens into the demo"
          src={staticFile("audio/whoosh.mp3")}
          from={AUDIO.whooshes[0] + AUDIO.whooshDelay}
          volume={AUDIO.whooshVolume}
        />
        <Audio
          name="Whoosh: halo opens into the proof points"
          src={staticFile("audio/whoosh.mp3")}
          from={AUDIO.whooshes[1] + AUDIO.whooshDelay}
          volume={AUDIO.whooshVolume}
        />
        <Audio
          name="Whoosh: halo opens into the end card"
          src={staticFile("audio/whoosh.mp3")}
          from={AUDIO.whooshes[2] + AUDIO.whooshDelay}
          volume={AUDIO.whooshVolume}
        />
      </Track>

      {withMusic ? (
        <Track name="Music" durationInFrames={DURATION}>
          {/* placeholder bed: replace public/audio/music-bed.mp3 with a real file of the same name */}
          <Audio
            name="Music bed"
            src={staticFile("audio/music-bed.mp3")}
            volume={(f) =>
              interpolate(
                f,
                [0, AUDIO.musicFadeIn, DURATION - AUDIO.musicFadeOut, DURATION],
                [0, 0.6, 0.6, 0],
                { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
              )
            }
          />
        </Track>
      ) : null}
    </AbsoluteFill>
  );
};
