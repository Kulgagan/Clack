// font.ts: STIX Two Text, the face of the Clack wordmark (assets/Logo with wordmark@2x.png).
// Found by rendering "Clack" in 70 serif families and measuring glyph overlap with the logo's
// letters: STIX Two Text Regular matched best by a wide margin (0.86 mean IoU per glyph; next
// best 0.80). It is also a macOS system font. Bundled under the SIL OFL (public/fonts/OFL.txt).
import {loadFont} from '@remotion/fonts';
import {staticFile} from 'remotion';

export const SERIF = 'STIX Two Text';

const LATIN =
  'U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD';
const LATIN_EXT =
  'U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF';

// (skipped outside a browser: the cue exporter imports scenes in Node)
for (const style of typeof document === 'undefined' ? [] : (['Roman', 'Italic'] as const)) {
  for (const [part, range] of [
    ['latin', LATIN],
    ['latinext', LATIN_EXT],
  ] as const) {
    loadFont({
      family: SERIF,
      url: staticFile(`fonts/STIXTwoText-${style}-${part}.woff2`),
      weight: '400 700',
      style: style === 'Italic' ? 'italic' : 'normal',
      unicodeRange: range,
      format: 'woff2',
    });
  }
}
