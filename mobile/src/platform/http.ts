import type { FetchLike } from "../core/api";

export const fetchWithTimeout: FetchLike = async (url, { timeoutMs, ...init }) => {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
};
