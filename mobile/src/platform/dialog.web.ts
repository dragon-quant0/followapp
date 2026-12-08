// The browser's dialogs (react-native-web's Alert shows nothing).
export function notice(title: string, text: string, vibrate = false): void {
  if (vibrate && "vibrate" in navigator) {
    navigator.vibrate(200);
  }
  window.alert(text ? `${title}\n\n${text}` : title);
}

export function ask(title: string, text: string, _cancel: string, _accept: string, onAccept: () => void): void {
  if (window.confirm(text ? `${title}\n\n${text}` : title)) {
    onAccept();
  }
}
