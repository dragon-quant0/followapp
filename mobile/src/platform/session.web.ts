// No foreground service in a browser: the web app's notifications are Web Push (push.web.ts).
export const backgroundAvailable = false;

export async function startBackground(_title: string, _text: string): Promise<boolean> {
  return false;
}

export function updateBackground(_title: string, _text: string): boolean {
  return false;
}

export function stopBackground(): void {}

export function notifyInBackground(_title: string, _text: string): boolean {
  return false;
}
