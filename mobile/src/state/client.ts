// The one API client of the app, over the configured servers.
import { ApiClient } from "../core/api";
import { ServerPool } from "../core/failover";
import { config } from "../platform/config";
import { fetchWithTimeout } from "../platform/http";

export const pool = new ServerPool(config.servers);
export const api = new ApiClient(pool, fetchWithTimeout);
