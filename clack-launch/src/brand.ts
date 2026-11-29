// brand.ts: Clack's paper-and-ink tokens (from shell/Clack/App/Brand.swift) and the film's type.
import {loadFont} from '@remotion/google-fonts/Newsreader';
import {useVideoConfig} from 'remotion';

// Closest free serif to the app's New York / a Times feel, from Google Fonts.
export const {fontFamily: SERIF} = loadFont('normal', {
  weights: ['400', '500'],
  subsets: ['latin'],
});

// UI text inside rebuilt product screens (the app uses SF; Remotion renders on macOS here).
export const SANS = '-apple-system, "SF Pro Text", "Helvetica Neue", Helvetica, Arial, sans-serif';

export const PAPER = '#F4EFE6';
export const PAPER_HI = '#FAF7F1';
export const INK = '#111111';
export const INK_2 = '#3D3934';
export const MUTED = '#6B655C';
// The one accent: the buddy's default colour in the app (Ember, settings buddy.color).
export const EMBER = '#FF5A36';

export type Format = 'wide' | 'tall';

/** 16:9 or 9:16, from the composition's own size. */
export const useFormat = (): Format => {
  const {width, height} = useVideoConfig();
  return height > width ? 'tall' : 'wide';
};
