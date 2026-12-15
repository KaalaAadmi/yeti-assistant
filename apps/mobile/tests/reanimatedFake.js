// Reanimated's own mock needs native worklets. The app uses only these few pieces, so fake just them.
// expo-router's test helper requires "react-native-reanimated/mock", which jest maps to this file.
const { View } = require("react-native");

const chain = new Proxy({}, { get: (_t, k) => (typeof k === "string" ? () => chain : undefined) });

module.exports = {
  __esModule: true,
  default: { View },
  Easing: { bezier: () => (t) => t },
  FadeIn: chain,
  FadeInDown: chain,
  SlideInDown: chain,
  useReducedMotion: () => false,
};
