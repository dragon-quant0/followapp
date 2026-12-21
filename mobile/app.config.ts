import type { ExpoConfig } from "expo/config";

// Build-time settings come from the environment (CI secrets and variables or
// a local shell), never from the repo: FOLLOW_SERVERS, JPUSH_APP_KEY, ...
const servers = (process.env.FOLLOW_SERVERS ?? "http://127.0.0.1:8800")
  .split(",")
  .map((url: string) => url.trim().replace(/\/$/, ""))
  .filter(Boolean);
const jpushAppKey = process.env.JPUSH_APP_KEY ?? "";
const jpushChannel = process.env.JPUSH_CHANNEL ?? "default";
const appId = process.env.APP_ID ?? "site.dragonquant0.followapp";
// AppGallery Connect refuses a HarmonyOS bundle name that an Android app uses
// (Huawei's push for the Android app on older Huawei phones needs the Android
// package registered there) or that contains a reserved word such as "harmony".
const harmonyBundleName = process.env.HARMONY_BUNDLE_NAME ?? "site.dragonquant0.gencang";
const version = process.env.APP_VERSION ?? "1.0.0";
const build = Number(process.env.APP_BUILD ?? "1");

// The SPKI SHA-256 of the CAs the servers' certificates may chain to: Let's
// Encrypt's ISRG Root X1, X2, YE and YR, read from letsencrypt.org on
// 2026-12-08 (docs/05_security.md). Pinning CAs, not the server's own key,
// survives every certificate renewal.
const LETS_ENCRYPT_PINS = [
  "C5+lpZ7tcVwmwQIMcRtPbsQtWLABXhQzejna0wHFr8M=",
  "diGVwiVYbubAI3RW4hB9xU8e/CH2GnkuvVFZE8zmgzI=",
  "sCkq5UWXjg+7mKu9lMhhYF5bGLsy7VI/UNW3tccdR7w=",
  "fk6IOKit1ild5647BH06ujSIq5XbCgqlbYl6ANhhi88=",
];
const pins = (process.env.FOLLOW_PINS ?? LETS_ENCRYPT_PINS.join(","))
  .split(",")
  .map((pin: string) => pin.trim())
  .filter(Boolean);
// Android stops enforcing the pins after this day, so an app nobody updated
// keeps working if the CAs change; iOS has no such date.
const pinExpiration = process.env.FOLLOW_PIN_EXPIRATION ?? "2028-12-31";

// expo-harmony reads platforms, experiments.outOfTreePlatforms and harmony,
// which Expo's own type does not know.
type Config = ExpoConfig & { harmony: Record<string, unknown>; experiments: Record<string, unknown> };

export default (): Config => ({
  // Chinese display name on purpose: shown on the customers' home screens.
  name: "跟仓助手",
  slug: "follow-signals",
  version,
  // Three rising red candles (red is up on the A-share market); assets/render.sh
  icon: "./assets/icon.png",
  orientation: "portrait",
  userInterfaceStyle: "light",
  platforms: ["ios", "android", "harmony"] as unknown as ExpoConfig["platforms"],
  experiments: { outOfTreePlatforms: true },
  android: {
    package: appId,
    versionCode: build,
    adaptiveIcon: { foregroundImage: "./assets/adaptive-icon.png", backgroundColor: "#0f172a" },
  },
  ios: {
    bundleIdentifier: appId,
    buildNumber: String(build),
    infoPlist: { UIBackgroundModes: ["remote-notification"], ITSAppUsesNonExemptEncryption: false },
  },
  harmony: {
    bundleName: harmonyBundleName,
    // Chinese on purpose, as name above.
    label: "跟仓助手",
    icon: "./assets/icon.png",
    versionCode: build,
    versionName: version,
    permissions: [{ name: "ohos.permission.INTERNET" }, { name: "ohos.permission.GET_NETWORK_INFO" }],
    ...(process.env.EXPO_HARMONY_SIGNING_CONFIG_FILE
      ? { signingConfigFile: process.env.EXPO_HARMONY_SIGNING_CONFIG_FILE }
      : {}),
  },
  plugins: [
    "expo-secure-store",
    // Chinese on purpose: iOS shows it when the app first asks for Face ID.
    ["expo-local-authentication", { faceIDPermission: "使用面容 ID 登录跟仓助手" }],
    "@expo-harmony/expo-constants",
    ["./plugins/withJPush", { appKey: jpushAppKey, channel: jpushChannel }],
    ["./plugins/withNetworkSecurity", { servers, pins, pinExpiration }],
    // Last: it registers the HarmonyOS base mods the plugins above add to.
    "@expo-harmony/prebuild-config",
  ],
  extra: {
    servers,
    jpushAppKey,
    jpushChannel,
    jpushProduction: process.env.JPUSH_PRODUCTION === "1",
  },
});
