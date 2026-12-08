import { Linking } from "react-native";

// A page outside the app (East Money's quote page) in the phone's browser.
export function openExternal(url: string): Promise<void> {
  return Linking.openURL(url);
}
