"use client";
// =============================================================================
// === frontend/components/StaffReadOnly.tsx ===
// G38-3 (23 Des 2026): pages a Staf HR may read but not change (Lokasi, Shift, Pengaturan cuti, Produksi).
// The server refuses every change from them anyway (IsCompanyStaffRead); this only keeps the page honest:
//   useStaffView()  true for a Staf HR
//   <ReadOnlyNote/> the one line that says why nothing can be changed here
//   <ReadOnly on>   a <fieldset disabled>: every field and button inside is switched off, links still work
// G39-2: what may be changed is the role's level per area: useAreaLevel("lokasi") is "edit" for HR always, and for a
// staff login whatever Pengaturan → Akses pengguna says. The layout shows the read-only note for a «Lihat» page.
// =============================================================================
import { useAuth } from "@/context/AuthContext";
import { Level, isStaff, staffLevel } from "@/lib/staff";
import { Eye } from "lucide-react";

export const useStaffView = () => isStaff(useAuth().orgRole);

/** The acting user's level for an area: "edit" for HR; the role's for a staff login. */
export function useAreaLevel(area: string): Level {
  const { orgRole, access } = useAuth();
  if (!isStaff(orgRole)) return "edit";
  return access ? ((access[area] as Level | undefined) ?? "none") : staffLevel(area);
}

export function ReadOnlyNote({ what = "halaman ini" }: { what?: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, background: "var(--info-soft)", border: "1px solid var(--info-line)",
                  borderRadius: 10, padding: "9px 12px", fontSize: 13.5, color: "var(--ink-soft)", marginBottom: 14 }}>
      <Eye size={15} style={{ flexShrink: 0, color: "var(--action)" }} />
      <span>Peran Anda hanya melihat {what}. Yang mengubah HR.</span>
    </div>
  );
}

export function ReadOnly({ on, children }: { on: boolean; children: React.ReactNode }) {
  if (!on) return <>{children}</>;
  return <fieldset disabled style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>{children}</fieldset>;
}
