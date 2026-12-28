// The browser's back button: every screen the app opens adds a history entry, so
// back closes the screen; the ‹ 返回 button goes through the history too, which
// keeps both in step. From the home screen back leaves the page as usual.
export function onSystemBack(handler: () => boolean): () => void {
  const listener = () => {
    handler();
  };
  window.addEventListener("popstate", listener);
  return () => window.removeEventListener("popstate", listener);
}

export function screenPushed(): void {
  window.history.pushState({ followapp: true }, "");
}

export function goBack(_pop: () => void): void {
  window.history.back();
}
