// Primary / backup servers: keep using the last server that answered, skip a
// failed one for a cooldown period, fall back to it when nothing else works.

export class ServerPool {
  private preferred = 0;
  private readonly badUntil = new Map<string, number>();

  constructor(
    readonly urls: string[],
    private readonly cooldownMs = 60_000,
    private readonly now: () => number = Date.now,
  ) {
    if (urls.length === 0) {
      throw new Error("at least one server URL is required");
    }
  }

  ordered(): string[] {
    const rotated = this.urls.map((_, i) => this.urls[(this.preferred + i) % this.urls.length]);
    const time = this.now();
    const healthy = rotated.filter((url) => (this.badUntil.get(url) ?? 0) <= time);
    const cooling = rotated.filter((url) => (this.badUntil.get(url) ?? 0) > time);
    return [...healthy, ...cooling];
  }

  current(): string {
    return this.ordered()[0];
  }

  markGood(url: string): void {
    const index = this.urls.indexOf(url);
    if (index >= 0) {
      this.preferred = index;
    }
    this.badUntil.delete(url);
  }

  markBad(url: string): void {
    this.badUntil.set(url, this.now() + this.cooldownMs);
  }
}
