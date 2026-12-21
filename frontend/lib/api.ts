// =============================================================================
// === frontend/lib/api.ts ===
// Every request to the server goes through here: it carries the login of its area (lib/auth.ts) and renews it.
//
// G33-4 (16 Des 2026), renewing:
//   * the server gives a new refresh token each time and switches the old one off: both tokens are stored;
//   * one renewal at a time, also across tabs (navigator.locks); a tab that waited uses what the first one got;
//   * only the server saying "this login is over" (401) ends it. No signal, a server restarting: the login stays,
//     and the page gets the error it can show.
// =============================================================================
import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import { Area, currentArea, sameOwner, tokenStorage } from "./auth";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8002";
const RENEW_TIMEOUT = 20000;

// logging in: no old login goes along, and a 401 means "wrong password", not "login over"
const PUBLIC = ["/api/auth/login/", "/api/auth/register/", "/api/worker/login/"];

interface AppConfig extends InternalAxiosRequestConfig {
  _area?:    Area;
  _token?:   string | null;        // the access token it was sent with
  _retried?: boolean;              // renewed and sent again once already
}

class LoginOver extends Error {}

const api = axios.create({ baseURL: API_BASE_URL });

api.interceptors.request.use((config: AppConfig) => {
  if (PUBLIC.includes(config.url ?? "")) return config;
  const area = (config._area ??= currentArea());
  if (!sameOwner(area)) {                                  // another person logged in: never send in his name
    window.location.reload();
    return new Promise<AppConfig>(() => { /* the page is going away */ });
  }
  config._token = tokenStorage.getAccess(area);
  if (config._token) config.headers.Authorization = `Bearer ${config._token}`;
  return config;
});

async function renewNow(area: Area, used: string | null | undefined): Promise<void> {
  if (tokenStorage.getAccess(area) !== used) return;       // another tab was first (or logged out)
  const refresh = tokenStorage.getRefresh(area);
  if (!refresh) throw new LoginOver();
  try {
    const { data } = await axios.post(`${API_BASE_URL}/api/auth/refresh/`, { refresh }, { timeout: RENEW_TIMEOUT });
    if (tokenStorage.getRefresh(area) === refresh) tokenStorage.renew(data.access, data.refresh ?? refresh, area);
  } catch (err) {
    if ((err as AxiosError).response?.status !== 401) throw err;
    if (tokenStorage.getRefresh(area) === refresh) throw new LoginOver();
  }
}

const renewing: Partial<Record<Area, Promise<void>>> = {};

/** One tab at a time, where the browser can do that. */
async function renewAlone(area: Area, used: string | null | undefined): Promise<void> {
  if (navigator.locks) await navigator.locks.request(`seegaji-login-${area}`, () => renewNow(area, used));
  else await renewNow(area, used);
}

/** Several requests failing at once share one renewal. */
function renew(area: Area, used: string | null | undefined): Promise<void> {
  renewing[area] ??= renewAlone(area, used).finally(() => { delete renewing[area]; });
  return renewing[area]!;
}

/** The login is over: forget it; pages that need one go to their own login page. */
function toLogin(area: Area) {
  tokenStorage.clear(area);
  const path = window.location.pathname;
  if (area === "phone") { if (path !== "/karyawan") window.location.href = "/karyawan"; }                // G36-7
  else if (path.startsWith("/dashboard") || path.startsWith("/cetak")) window.location.href = "/login";
}

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as AppConfig | undefined;
    if (error.response?.status !== 401 || !config?._area) return Promise.reject(error);
    const area = config._area;
    if (config._retried) {                                 // a brand-new token refused as well
      toLogin(area);
      return Promise.reject(error);
    }
    config._retried = true;
    try {
      await renew(area, config._token);
    } catch (err) {
      if (!(err instanceof LoginOver)) return Promise.reject(err);      // no signal: still logged in
      toLogin(area);
      return Promise.reject(error);
    }
    return api(config);
  }
);

export default api;
