// =============================================================================
// === frontend/lib/useView.ts ===
// G34-1 (17 Des 2026): one account, one address; the screen decides the layout. "phone" = a narrow screen, or a phone
// held sideways (low, and touched with a finger). Measured, never guessed from the device's name, so a tablet, a new
// phone or a narrow window all work, and turning the phone or resizing follows at once.
// "Tampilan lengkap" (Lainnya) shows the laptop layout on this phone until it is turned off; kept per browser.
// =============================================================================
import { useSyncExternalStore } from "react";

export type View = "laptop" | "phone" | "full";           // full = the laptop layout, asked for on a phone
const PHONE = "(max-width: 767px), (max-height: 500px) and (pointer: coarse)";
const KEY = "seegaji.view";

let full: boolean | null = null;                           // also remembered here, for browsers without storage
const listeners = new Set<() => void>();

function wantsFull(): boolean {
  if (full === null) {
    try { full = localStorage.getItem(KEY) === "full"; } catch { full = false; }
  }
  return full;
}

export function setFullView(on: boolean) {
  full = on;
  try { if (on) localStorage.setItem(KEY, "full"); else localStorage.removeItem(KEY); } catch { /* only not remembered */ }
  listeners.forEach((f) => f());
}

function subscribe(changed: () => void) {
  const q = window.matchMedia(PHONE);
  q.addEventListener("change", changed);
  listeners.add(changed);
  return () => { q.removeEventListener("change", changed); listeners.delete(changed); };
}

const now = (): View => (!window.matchMedia(PHONE).matches ? "laptop" : wantsFull() ? "full" : "phone");

export function useView(): View {
  return useSyncExternalStore(subscribe, now, () => "laptop");
}
