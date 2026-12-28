// One named browser tab for every outside page: a second stock replaces the first
// instead of opening yet another tab.
export function openExternal(url: string): Promise<void> {
  const tab = window.open(url, "followapp-quote");
  if (!tab) {
    return Promise.reject(new Error("popup blocked"));
  }
  tab.focus();
  return Promise.resolve();
}
