// Motion tokens as Reanimated helpers. Reduce Motion turns every movement into a short fade.
import { Easing, FadeIn, FadeInDown, SlideInDown, useReducedMotion } from "react-native-reanimated";

import { motion } from "./theme";

const REDUCED_FADE_MS = 200; // the design's rule for Reduce Motion. It is not a token.

const [x1, y1, x2, y2] = motion.emphasisEasing.match(/-?[\d.]+/g)!.map(Number);
export const emphasis = Easing.bezier(x1, y1, x2, y2);

/** A new row or bubble: fades in and rises 8 px. */
export const rise = (reduce: boolean) =>
  reduce ? FadeIn.duration(REDUCED_FADE_MS) : FadeInDown.duration(motion.standardMs).withInitialValues({ transform: [{ translateY: 8 }] });

/** The approval sheet slides up. */
export const sheetIn = (reduce: boolean) =>
  reduce ? FadeIn.duration(REDUCED_FADE_MS) : SlideInDown.duration(motion.emphasisMs).easing(emphasis);

export const fade = (reduce: boolean) => FadeIn.duration(reduce ? REDUCED_FADE_MS : motion.emphasisMs);

export const useReduceMotion = useReducedMotion;
