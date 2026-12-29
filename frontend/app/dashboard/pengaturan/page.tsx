"use client";
// =============================================================================
// /dashboard/pengaturan — everything a company sets up once (G30-1, 10 Des 2026). The cards come from
// lib/settingsNav.ts; each opens its own page (the URLs did not change). "Profil perusahaan" and "Pengguna" only
// for owner / admin.
// =============================================================================
import { useAuth } from "@/context/AuthContext";
import { SETTINGS_GROUPS, SettingsCard } from "@/lib/settingsNav";
import { isStaff, staffMayOpen } from "@/lib/staff";                                          // G38-3
import { BookOpen, Building2, CalendarOff, ChevronRight, Clock, History, Landmark, MapPin, PartyPopper, ShieldCheck, UserCog, Wallet } from "lucide-react";
import Link from "next/link";

const ICONS: Record<SettingsCard["icon"], typeof Wallet> = {
  users: UserCog, map: MapPin, clock: Clock, wallet: Wallet, shield: ShieldCheck, landmark: Landmark, calendar: CalendarOff,
  book: BookOpen,                                                                               // G30-2
  building: Building2,                                                                          // G33-1
  history: History,                                                                             // G45-3b
  holiday: PartyPopper,                                                                         // G45-5b
};

export default function PengaturanPage() {
  const { orgRole } = useAuth();
  const manager = orgRole === "owner" || orgRole === "admin";
  const staff = isStaff(orgRole);                                                             // G38-3
  return (
    <div style={{ maxWidth: 960 }}>
      <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Pengaturan</h1>
      <p style={{ color: "var(--steel)", margin: "0 0 18px", fontSize: 14, maxWidth: 680 }}>
        Yang diatur sekali untuk perusahaan: akses, lokasi dan jam kerja, aturan gaji, cuti, dan hari libur.
        Perubahan berlaku untuk payroll yang masih draft; payroll yang sudah dikunci tidak berubah.
        {staff && " Staf HR hanya melihat; yang mengubah HR."}
      </p>
      {SETTINGS_GROUPS.map((g) => {
        const cards = g.cards.filter((c) => (!c.managersOnly || manager) && (!staff || staffMayOpen(c.href)));   // G38-3
        if (cards.length === 0) return null;
        return (
          <section key={g.title} style={{ marginBottom: 22 }}>
            <div className="label" style={{ marginBottom: 8 }}>{g.title}</div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))", gap: 12 }}>
              {cards.map((c) => {
                const Icon = ICONS[c.icon];
                return (
                  <Link key={c.href} href={c.href} className="card"
                        style={{ display: "flex", alignItems: "flex-start", gap: 12, textDecoration: "none", color: "var(--ink)", padding: 16 }}>
                    <Icon size={20} style={{ color: "var(--midnight)", flexShrink: 0, marginTop: 2 }} />
                    <div style={{ flexGrow: 1, minWidth: 0 }}>
                      <div style={{ fontWeight: 700, fontSize: 15 }}>{c.title}</div>
                      <div style={{ fontSize: 13, color: "var(--steel)", marginTop: 2 }}>{c.hint}</div>
                    </div>
                    <ChevronRight size={18} style={{ color: "var(--steel)", flexShrink: 0, marginTop: 2 }} />
                  </Link>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
}
