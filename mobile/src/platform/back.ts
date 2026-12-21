// The system back: Android's gesture or key, HarmonyOS's swipe. iOS has none for
// this kind of screen (the ‹ 返回 buttons).
import { BackHandler } from "react-native";

// handler returns false when there is nothing to go back to: the system leaves the app
export function onSystemBack(handler: () => boolean): () => void {
  const subscription = BackHandler.addEventListener("hardwareBackPress", handler);
  return () => subscription.remove();
}

export function screenPushed(): void {}

// the ‹ 返回 button
export function goBack(pop: () => void): void {
  pop();
}
