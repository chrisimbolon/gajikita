// =============================================================================
// === frontend/lib/staff.ts ===
// G38-1 (22 Des 2026): "Staf HR (tanpa uang)" — which office pages they open. The server is what keeps money away
// (backend/apps/organizations/permissions.py: closed by default); this list only keeps the menu and the pages honest,
// so a Staf HR never lands on a page that would answer "403". Add a page here only after its API is opened for them.
// G38-2 (22 Des 2026): + Perlu Tinjau (all its pages), Catatan HR, Kejadian, Log kehadiran, Lembur and SPL. Those
// answers carry no rupiah for a Staf HR (backend/apps/organizations/money.py), and she never decides her own days.
// G38-3 (23 Des 2026): + Ringkasan (overtime in minutes, no rupiah), Produksi (quantities only) and, only to read,
// Pengaturan with Lokasi, Shift and Pengaturan cuti (components/StaffReadOnly.tsx).
// G39-2 (23 Des 2026): the role decides (Pengaturan → Akses pengguna). Every page belongs to an area; the server sends
// the role's Tidak / Lihat / Ubah per area (/api/organizations/mine/ "access") and AuthContext hands it here. «Tidak»
// = the page is not in the menu and not opened, «Lihat» = read-only. The server checks the same table on every call
// (backend/apps/organizations/access.py), so this only keeps the screens honest.
// =============================================================================
export const STAFF_ROLE = "staff";
export const STAFF_HOME = "/dashboard/absensi";

export type Level = "none" | "view" | "edit";
export type Levels = Record<string, Level>;

// the built-in «Staf HR (tanpa uang)» (= backend access.py), used until the server has answered
export const STAF_HR_LEVELS: Levels = {
  ringkasan: "view", absensi: "edit", import_mesin: "edit", tinjau: "edit", catatan: "edit", lembur: "edit",
  cuti: "edit", sisa_cuti: "view", karyawan_daftar: "view", karyawan_detail: "edit", produksi: "view",
  lokasi: "view", shift: "view", pengaturan_cuti: "view",
};
// areas that have no «Ubah» (a «Lihat» there is the whole area, no read-only note)
export const VIEW_ONLY_AREAS = new Set(["ringkasan", "sisa_cuti", "karyawan_daftar"]);

let current: Levels = STAF_HR_LEVELS;
/** AuthContext: the levels of the staff login (null for HR: everything). */
export function setStaffAccess(levels: Levels | null | undefined) { current = { ...STAF_HR_LEVELS, ...(levels ?? {}) }; }
export const staffLevel = (area: string): Level => current[area] ?? "none";

// Every page a staff role can ever open, by area (several = any of them opens it). Pages always open: their own.
const PAGE_AREAS: Record<string, string[]> = {
  "/dashboard": ["ringkasan"],
  "/dashboard/absensi": ["absensi"], "/dashboard/absensi/rekap": ["absensi"], "/dashboard/absensi/log": ["absensi"],
  "/dashboard/absensi/tinjau": ["tinjau"], "/dashboard/absensi/tinjau/harian": ["tinjau"],
  "/dashboard/absensi/tinjau/periode": ["tinjau"], "/dashboard/absensi/tinjau/lembur": ["tinjau"],
  "/dashboard/absensi/tinjau/catatan": ["tinjau"],
  "/dashboard/absensi/catatan-hr": ["catatan"], "/dashboard/absensi/kejadian": ["catatan"],
  "/dashboard/lembur": ["lembur"], "/dashboard/lembur/spl": ["lembur"],
  "/dashboard/cuti": ["cuti", "sisa_cuti"], "/dashboard/cuti/pengaturan": ["pengaturan_cuti"],
  "/dashboard/karyawan": ["karyawan_daftar"],
  "/dashboard/produksi": ["produksi"],
  "/dashboard/lokasi": ["lokasi"], "/dashboard/shift": ["shift"],
};
const ALWAYS = new Set(["/dashboard/akun", "/dashboard/panduan", "/dashboard/menu", "/dashboard/pengaturan"]);

/** The area of a page (the first one), for its read-only note; null = not an area page. */
export function pageArea(pathname: string): string | null {
  const p = pathname.replace(/\/+$/, "") || "/";
  const areas = PAGE_AREAS[p];
  if (!areas) return null;
  return areas.find((a) => staffLevel(a) !== "none") ?? areas[0];
}

/** Where a staff login lands: the first page her role opens. */
export function staffHome(): string {
  for (const p of ["/dashboard", "/dashboard/absensi", "/dashboard/absensi/tinjau", "/dashboard/cuti",
                   "/dashboard/lembur", "/dashboard/karyawan", "/dashboard/produksi"]) {
    if (staffMayOpen(p)) return p;
  }
  return "/dashboard/akun";
}

// (G38's fixed page list lived here; since G39-2 the role decides: PAGE_AREAS above.)

export const isStaff = (orgRole: string | null | undefined) => orgRole === STAFF_ROLE;

/** May a staff login open this page? Exact paths: a sub-page is closed until it is listed; then its role decides. */
export function staffMayOpen(pathname: string): boolean {
  const p = pathname.replace(/\/+$/, "") || "/";
  if (ALWAYS.has(p)) return true;
  const areas = PAGE_AREAS[p];
  return !!areas && areas.some((a) => staffLevel(a) !== "none");
}
