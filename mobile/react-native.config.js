// RNOH's CLI config (expo-harmony's prebuild needs its link-harmony command),
// and react-native-worklets kept off Android and iOS: it comes with RNOH's
// worklets port, which @expo-harmony/expo-modules-core needs on HarmonyOS,
// and the app uses no worklets elsewhere.
const harmony = require("@react-native-oh/react-native-harmony-cli/react-native.config.js");

module.exports = {
  ...harmony,
  dependencies: {
    ...(harmony.dependencies || {}),
    "react-native-worklets": { platforms: { android: null, ios: null } },
  },
};
