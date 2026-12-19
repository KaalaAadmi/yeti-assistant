// Reanimated's own mock needs native worklets. The app uses only these few pieces, so fake just them.
// expo-router's test helper requires "react-native-reanimated/mock", which jest maps to this file.
const { View } = require("react-native");

const chain = new Proxy({}, { get: (_t, k) => (typeof k === "string" ? () => chain : undefined) });

module.exports = {
  __esModule: true,
  default: { View },
  Easing: {
    bezier: () => (t) => t,
    inOut: () => (t) => t,
    linear: (t) => t,
    ease: (t) => t,
  },
  FadeIn: chain,
  FadeInDown: chain,
  SlideInDown: chain,
  useReducedMotion: () => global.__reduceMotion === true,
  useSharedValue: (initial) => ({ value: initial }),
  useAnimatedStyle: (updater) => updater(),
  withTiming: (toValue) => toValue,
  withRepeat: jest.fn((animation) => animation),
  withSequence: (...animations) => animations[0],
  cancelAnimation: () => {},
};
