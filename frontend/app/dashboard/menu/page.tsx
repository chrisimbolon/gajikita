"use client";
// =============================================================================
// /dashboard/menu — "Lainnya" on the phone's bottom menu (G34-1, 17 Des 2026): every page of the sidebar as a list
// (the same GROUPS, so a new page shows up in both), then settings, account, the guide, "Tampilan lengkap" and Keluar.
// =============================================================================
import { groupsFor } from "@/components/layout/Sidebar";                                     // G38-1
import { useAuth } from "@/context/AuthContext";
import { SETTINGS_HUB } from "@/lib/settingsNav";
import { isStaff } from "@/lib/staff";                                                        // G38-1
import { setFullView, useView } from "@/lib/useView";
import { BookOpen, ChevronRight, KeyRound, LogOut, Monitor, Settings } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { CSSProperties } from "react";

const row: CSSProperties = { display: "flex", alignItems: "center", gap: 13, width: "100%", minHeight: 50, padding: "0 16px", fontSize: 15,
                             fontWeight: 600, textAlign: "left", textDecoration: "none", color: "var(--ink)", background: "none",
                             border: "none", borderTop: "1px solid #E6EDF2" };
const IN_BAR = new Set(["/dashboard", "/dashboard/cuti", "/dashboard/karyawan"]);        // already in the bottom menu
const STAFF_TABS = new Set(["/dashboard/absensi", "/dashboard/cuti", "/dashboard/karyawan"]);   // G38-1: Staf HR's bar

export default function MenuPage() {
  const { user, logout, orgRole } = useAuth();
  const staff = isStaff(orgRole);                                                             // G38-1
  const router = useRouter();
  const view = useView();
  const groups = [
    ...groupsFor(orgRole).map((g) => ({ title: g.title, items: g.items.filter((x) => !(staff ? STAFF_TABS : IN_BAR).has(x.href)) })),
    { title: "Pengaturan & bantuan", items: [
      { href: SETTINGS_HUB, icon: Settings, label: "Pengaturan" },                              // G38-3: Staf HR too
      { href: "/dashboard/akun", icon: KeyRound, label: "Akun saya · ubah password" },
      { href: "/dashboard/panduan", icon: BookOpen, label: "Panduan" },
    ] },
  ].filter((g) => g.items.length > 0);
  return (
    <div style={{ maxWidth: 560 }}>
      <h1 className="display" style={{ fontSize: 24, margin: "2px 2px 4px" }}>Lainnya</h1>
      <p style={{ margin: "0 2px 14px", fontSize: 13.5, color: "var(--steel)" }}>
        Menghitung gaji, impor file dan pengaturan lebih nyaman di laptop.
      </p>
      {groups.map((g) => (
        <section key={g.title} style={{ marginBottom: 16 }}>
          <div className="label" style={{ margin: "0 2px 6px" }}>{g.title}</div>
          <div className="card" style={{ padding: 0, overflow: "hidden" }}>
            {g.items.map(({ href, icon: Icon, label }, i) => (
              <Link key={href} href={href} style={{ ...row, ...(i === 0 ? { borderTop: "none" } : {}) }}>
                <Icon size={19} style={{ color: "var(--midnight)", flexShrink: 0 }} />
                <span style={{ flexGrow: 1 }}>{label}</span>
                <ChevronRight size={18} style={{ color: "var(--steel)", flexShrink: 0 }} />
              </Link>
            ))}
          </div>
        </section>
      ))}
      <div className="card" style={{ padding: 0, overflow: "hidden" }}>
        {view === "phone" && (
          <button type="button" style={{ ...row, borderTop: "none" }} onClick={() => { setFullView(true); router.push("/dashboard"); }}>
            <Monitor size={19} style={{ color: "var(--midnight)", flexShrink: 0 }} /> Tampilan lengkap (seperti di laptop)
          </button>
        )}
        <button type="button" style={{ ...row, color: "var(--danger)", ...(view === "phone" ? {} : { borderTop: "none" }) }} onClick={logout}>
          <LogOut size={19} style={{ flexShrink: 0 }} /> Keluar
        </button>
      </div>
      <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "10px 4px 0", overflowWrap: "anywhere" }}>{user?.full_name} · {user?.email}</div>
    </div>
  );
}
