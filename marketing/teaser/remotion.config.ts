// remotion.config.ts: render settings for the teaser.
import {Config} from '@remotion/cli/config';

Config.setVideoImageFormat('jpeg');
Config.setJpegQuality(95);
Config.setOverwriteOutput(true);
// The container ships a headless Chromium; use it instead of downloading one.
if (process.env.REMOTION_CHROME ?? true) {
  Config.setBrowserExecutable(
    process.env.REMOTION_CHROME_PATH ??
      '/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell',
  );
}
Config.setChromiumOpenGlRenderer('swangle');
