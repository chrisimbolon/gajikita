// =============================================================================
// === frontend/lib/staff.ts ===
// G38-1 (22 Des 2026): "Staf HR (tanpa uang)" — which office pages they open. The server is what keeps money away
// (backend/apps/organizations/permissions.py: closed by default); this list only keeps the menu and the pages honest,
// so a Staf HR never lands on a page that would answer "403". Add a page here only after its API is opened for them.
// =============================================================================
export const STAFF_ROLE = "staff";
export const STAFF_HOME = "/dashboard/absensi";

const STAFF_PAGES = new Set([
  "/dashboard/absensi", "/dashboard/absensi/rekap", "/dashboard/karyawan", "/dashboard/cuti",
  "/dashboard/akun", "/dashboard/panduan", "/dashboard/menu",
]);

export const isStaff = (orgRole: string | null | undefined) => orgRole === STAFF_ROLE;

/** May a Staf HR open this page? (exact paths: a sub-page is closed until it is listed) */
export const staffMayOpen = (pathname: string) => STAFF_PAGES.has(pathname.replace(/\/+$/, "") || "/");
