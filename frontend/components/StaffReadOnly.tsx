"use client";
// =============================================================================
// === frontend/components/StaffReadOnly.tsx ===
// G38-3 (23 Des 2026): pages a Staf HR may read but not change (Lokasi, Shift, Pengaturan cuti, Produksi).
// The server refuses every change from them anyway (IsCompanyStaffRead); this only keeps the page honest:
//   useStaffView()  true for a Staf HR
//   <ReadOnlyNote/> the one line that says why nothing can be changed here
//   <ReadOnly on>   a <fieldset disabled>: every field and button inside is switched off, links still work
// =============================================================================
import { useAuth } from "@/context/AuthContext";
import { isStaff } from "@/lib/staff";
import { Eye } from "lucide-react";

export const useStaffView = () => isStaff(useAuth().orgRole);

export function ReadOnlyNote({ what = "halaman ini" }: { what?: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, background: "var(--info-soft)", border: "1px solid var(--info-line)",
                  borderRadius: 10, padding: "9px 12px", fontSize: 13.5, color: "var(--ink-soft)", marginBottom: 14 }}>
      <Eye size={15} style={{ flexShrink: 0, color: "var(--action)" }} />
      <span>Staf HR hanya melihat {what}. Yang mengubah HR.</span>
    </div>
  );
}

export function ReadOnly({ on, children }: { on: boolean; children: React.ReactNode }) {
  if (!on) return <>{children}</>;
  return <fieldset disabled style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>{children}</fieldset>;
}
