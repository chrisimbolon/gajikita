// =============================================================================
// === frontend/lib/staff.ts ===
// G38-1 (22 Des 2026): "Staf HR (tanpa uang)" — which office pages they open. The server is what keeps money away
// (backend/apps/organizations/permissions.py: closed by default); this list only keeps the menu and the pages honest,
// so a Staf HR never lands on a page that would answer "403". Add a page here only after its API is opened for them.
// G38-2 (22 Des 2026): + Perlu Tinjau (all its pages), Catatan HR, Kejadian, Log kehadiran, Lembur and SPL. Those
// answers carry no rupiah for a Staf HR (backend/apps/organizations/money.py), and she never decides her own days.
// G38-3 (23 Des 2026): + Ringkasan (overtime in minutes, no rupiah), Produksi (quantities only) and, only to read,
// Pengaturan with Lokasi, Shift and Pengaturan cuti (components/StaffReadOnly.tsx).
// =============================================================================
export const STAFF_ROLE = "staff";
export const STAFF_HOME = "/dashboard/absensi";

const STAFF_PAGES = new Set([
  "/dashboard/absensi", "/dashboard/absensi/rekap", "/dashboard/karyawan", "/dashboard/cuti",
  "/dashboard/akun", "/dashboard/panduan", "/dashboard/menu",
  // G38-2
  "/dashboard/absensi/tinjau", "/dashboard/absensi/tinjau/harian", "/dashboard/absensi/tinjau/periode",
  "/dashboard/absensi/tinjau/lembur", "/dashboard/absensi/tinjau/catatan", "/dashboard/absensi/catatan-hr",
  "/dashboard/absensi/kejadian", "/dashboard/absensi/log", "/dashboard/lembur", "/dashboard/lembur/spl",
  // G38-3
  "/dashboard", "/dashboard/produksi", "/dashboard/pengaturan", "/dashboard/lokasi", "/dashboard/shift",
  "/dashboard/cuti/pengaturan",
]);

export const isStaff = (orgRole: string | null | undefined) => orgRole === STAFF_ROLE;

/** May a Staf HR open this page? (exact paths: a sub-page is closed until it is listed) */
export const staffMayOpen = (pathname: string) => STAFF_PAGES.has(pathname.replace(/\/+$/, "") || "/");
