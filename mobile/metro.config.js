// One bundle per platform from the same source: iOS and Android with Expo
// SDK 55's react-native, HarmonyOS with RNOH (expo-harmony sets
// EXPO_METRO_TARGET=harmony for its commands).
const { getDefaultConfig } = require("expo/metro-config");
const { withHarmonyConfig } = require("@expo-harmony/metro-config");

const projectRoot = __dirname;
const isHarmony = process.env.EXPO_METRO_TARGET === "harmony";
const config = getDefaultConfig(projectRoot);

if (isHarmony) {
  // The generated native project holds copies of RNOH that are not sources.
  const blockList = config.resolver.blockList;
  config.resolver.blockList = [
    ...(Array.isArray(blockList) ? blockList : blockList ? [blockList] : []),
    /[\\/]harmony[\\/]/,
  ];
}

module.exports = withHarmonyConfig(config, {
  enabled: isHarmony,
  projectRoot,
  // RNOH 0.84 renders with React 19.2.3, Expo SDK 55 with 19.2.0: two copies, one per bundle.
  aliases: { react: "react-harmony" },
  // JPush has no HarmonyOS module: the app runs on the live WebSocket there.
  emptyModules: ["jpush-react-native", "jcore-react-native"],
});
