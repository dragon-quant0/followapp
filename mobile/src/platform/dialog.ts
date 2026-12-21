// The system's dialogs: a notice, and a question with one accepting button.
import { Alert, Vibration } from "react-native";

export function notice(title: string, text: string, vibrate = false): void {
  if (vibrate) {
    Vibration.vibrate();
  }
  Alert.alert(title, text);
}

export function ask(title: string, text: string, cancel: string, accept: string, onAccept: () => void): void {
  Alert.alert(title, text, [{ text: cancel, style: "cancel" }, { text: accept, onPress: onAccept }]);
}
