// =============================================================================
// === frontend/lib/auth.ts ===
// G33-4 (16 Des 2026): who is logged in, in this browser. Two separate logins, so an HR tab and a worker tab live
// side by side: "phone" for /absen/…, "office" for everything else. Within one of them all tabs share one login.
//
// A tab that shows one person must never send with another person's login (two HR people on one office PC: the
// change would be saved under the wrong name). So a tab remembers whose page it is (owner), and when the stored
// login becomes someone else's, or is gone, the tab reloads: watchLogin() at once, sameOwner() before any request.
// =============================================================================
export type Area = "office" | "phone";

const KEYS: Record<Area, { access: string; refresh: string }> = {
  office: { access: "gajikita_access",       refresh: "gajikita_refresh" },
  phone:  { access: "gajikita_phone_access", refresh: "gajikita_phone_refresh" },
};

export function areaOf(pathname: string): Area {
  return pathname === "/absen" || pathname.startsWith("/absen/") || pathname === "/karyawan" ? "phone" : "office";   // G36-7
}

export function currentArea(): Area {
  return typeof window === "undefined" ? "office" : areaOf(window.location.pathname);
}

/** Whose token this is (the user id inside it), or null. Only to compare; the server checks the token itself. */
function userOf(token: string | null): string | null {
  if (!token) return null;
  try {
    const body = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    return String(JSON.parse(atob(body)).user_id);
  } catch {
    return null;
  }
}

const owner: Record<Area, string | null> = { office: null, phone: null };     // whose page this tab shows

const read = (key: string) => (typeof window === "undefined" ? null : localStorage.getItem(key));

export const tokenStorage = {
  getAccess(area: Area = currentArea()):  string | null { return read(KEYS[area].access); },
  getRefresh(area: Area = currentArea()): string | null { return read(KEYS[area].refresh); },
  /** A login or a new password in this tab: the page is that person's from now on. */
  set(access: string, refresh: string, area: Area = currentArea()) {
    this.renew(access, refresh, area);
    owner[area] = userOf(access);
  },
  /** The same login, with its next tokens. */
  renew(access: string, refresh: string, area: Area) {
    localStorage.setItem(KEYS[area].refresh, refresh);
    localStorage.setItem(KEYS[area].access, access);
  },
  clear(area: Area = currentArea()) {
    localStorage.removeItem(KEYS[area].access);
    localStorage.removeItem(KEYS[area].refresh);
    owner[area] = null;
  },
  /** A worker's login found among the office ones (from before G33-4): put it where it belongs. */
  moveToPhone() {
    const access = this.getAccess("office"), refresh = this.getRefresh("office");
    if (access && refresh && !this.getAccess("phone")) this.renew(access, refresh, "phone");
    this.clear("office");
  },
};

/** False when the stored login is no longer the person this tab belongs to. The first login seen claims the tab. */
export function sameOwner(area: Area): boolean {
  const now = userOf(tokenStorage.getAccess(area));
  if (owner[area] === null) owner[area] = now;
  return owner[area] === now;
}

/** Reload this tab as soon as another tab logs in as someone else, or logs out. -> stop watching. */
export function watchLogin(area: Area): () => void {
  sameOwner(area);
  const check = () => { if (!sameOwner(area)) window.location.reload(); };
  const onStorage = (e: StorageEvent) => { if (e.key === null || e.key === KEYS[area].access) check(); };
  const onShow = () => { if (document.visibilityState === "visible") check(); };     // a tab that was asleep
  window.addEventListener("storage", onStorage);
  window.addEventListener("pageshow", onShow);
  document.addEventListener("visibilitychange", onShow);
  return () => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener("pageshow", onShow);
    document.removeEventListener("visibilitychange", onShow);
  };
}
