import Constants from "expo-constants";

// The web app is served by the server it talks to (deploy/cloud/cloud.sh).
export const config = {
  servers: [window.location.origin],
  jpushAppKey: "",
  jpushChannel: "",
  jpushProduction: false,
  version: Constants.expoConfig?.version ?? "",
};
