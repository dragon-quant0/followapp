// Expo config plugin: the Android manifest placeholders jpush-react-native
// reads at build time.  iOS needs the push capability and APNs certificates
// in the JPush console; see README.md.
const { withAppBuildGradle } = require("expo/config-plugins");

module.exports = function withJPush(config, { appKey = "", channel = "default" } = {}) {
  return withAppBuildGradle(config, (gradle) => {
    if (!gradle.modResults.contents.includes("JPUSH_APPKEY")) {
      gradle.modResults.contents = gradle.modResults.contents.replace(
        /defaultConfig\s*\{/,
        `defaultConfig {\n        manifestPlaceholders = [JPUSH_APPKEY: "${appKey}", JPUSH_CHANNEL: "${channel}"]`,
      );
    }
    return gradle;
  });
};
