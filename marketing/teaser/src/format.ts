// format.ts: which frame this render is for. "tall" is 1080 x 1920 for Instagram Reels (the main
// cut); "wide" is 1920 x 1080. Chosen by the render's input props ({"format": "tall"}) in the
// browser, or by TEASER_FORMAT in Node (the cue exporter). Read once, at load, by every layout.
import {getInputProps} from 'remotion';

const read = (): string => {
  if (typeof window === 'undefined') {
    return (typeof process !== 'undefined' && process.env.TEASER_FORMAT) || 'tall';
  }
  try {
    const p = getInputProps() as {format?: string};
    return p.format ?? 'tall';
  } catch {
    return 'tall';
  }
};

export const FORMAT = read() === 'wide' ? 'wide' : 'tall';
export const TALL = FORMAT === 'tall';
/** Pick a value by format. */
export const by = <T,>(tall: T, wide: T): T => (TALL ? tall : wide);
