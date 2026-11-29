import {Composition, Folder, Still} from 'remotion';
import {Launch} from './Launch';
import {MotionLab} from './lab/MotionLab';
import {DURATION, FPS} from './timeline';
import {TypeCheck} from './lab/TypeCheck';

export const RemotionRoot: React.FC = () => {
  return (
    <>
      {/* length and frame rate come from src/timeline.ts */}
      <Composition
        id="Launch-16x9"
        component={Launch}
        durationInFrames={DURATION}
        fps={FPS}
        width={1920}
        height={1080}
        defaultProps={{withMusic: true}}
      />
      <Composition
        id="Launch-9x16"
        component={Launch}
        durationInFrames={DURATION}
        fps={FPS}
        width={1080}
        height={1920}
        defaultProps={{withMusic: true}}
      />
      <Folder name="Lab">
        <Composition
          id="MotionLab"
          component={MotionLab}
          durationInFrames={150}
          fps={30}
          width={1920}
          height={1080}
        />
        <Still id="TypeCheck" component={TypeCheck} width={1920} height={1080} />
      </Folder>
    </>
  );
};
