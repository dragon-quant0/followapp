import Constants from "expo-constants";

interface Extra {
  servers?: string[];
  jpushAppKey?: string;
  jpushChannel?: string;
  jpushProduction?: boolean;
}

const extra = (Constants.expoConfig?.extra ?? {}) as Extra;

export const config = {
  servers: extra.servers && extra.servers.length > 0 ? extra.servers : ["http://127.0.0.1:8800"],
  jpushAppKey: extra.jpushAppKey ?? "",
  jpushChannel: extra.jpushChannel ?? "default",
  jpushProduction: extra.jpushProduction ?? false,
  version: Constants.expoConfig?.version ?? "",
};
