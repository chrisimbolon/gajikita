"use client";
// The office sidebar: Midnight, with the active page lifted and counts in Marigold (theme "Arah A", 28 Oct 2026).
// G30-1 (10 Des 2026): grouped (Kerja harian / Gaji / Orang) so it stays short as SeeGaji grows; everything set up
// once (Lokasi, Shift, Pengguna, payroll and cuti settings) lives under one "Pengaturan" (lib/settingsNav.ts).
import Wordmark from "@/components/Wordmark";
import { useAuth } from "@/context/AuthContext";
import { hrKasbonApi } from "@/lib/api/kasbon";                                                // G29-3
import { SETTINGS_HUB, isSettingsPath } from "@/lib/settingsNav";                              // G30-1
import { BookOpen, CalendarCheck, CalendarOff, ClipboardCheck, ClipboardList, FileSpreadsheet, KeyRound, LayoutDashboard, LogOut,
         Settings, Timer, Truck, Users, Wallet, Zap } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

type Item = { href: string; icon: typeof Wallet; label: string; badge?: "kasbon" };
const GROUPS: { title: string; items: Item[] }[] = [
  {
    title: "Kerja harian",
    items: [
      { href: "/dashboard", icon: LayoutDashboard, label: "Ringkasan" },
      { href: "/dashboard/absensi/tinjau", icon: ClipboardCheck, label: "Perlu Tinjau" },
      { href: "/dashboard/absensi", icon: CalendarCheck, label: "Absensi" },
      { href: "/dashboard/absensi/catatan-hr", icon: ClipboardList, label: "Catatan HR" },   // G28-2b
      { href: "/dashboard/absensi/kejadian", icon: Zap, label: "Kejadian" },                  // G17-2
      { href: "/dashboard/lembur", icon: Timer, label: "Lembur" },
      { href: "/dashboard/cuti", icon: CalendarOff, label: "Cuti & Izin" },
    ],
  },
  {
    title: "Gaji",
    items: [
      { href: "/dashboard/payroll", icon: Wallet, label: "Payroll", badge: "kasbon" },        // G29-3: kasbon waiting
      { href: "/dashboard/laporan", icon: FileSpreadsheet, label: "Laporan" },                // G27-1
      { href: "/dashboard/produksi", icon: Truck, label: "Produksi" },                        // G26-2
    ],
  },
  {
    title: "Orang",
    items: [{ href: "/dashboard/karyawan", icon: Users, label: "Karyawan" }],
  },
];

const pill: React.CSSProperties = { marginLeft: "auto", background: "var(--marigold)", color: "var(--midnight)",
                                    borderRadius: 999, padding: "0 8px", fontSize: 12, fontWeight: 800 };

function NavLink({ href, icon: Icon, label, active, count }: { href: string; icon: typeof Wallet; label: string;
                                                                 active: boolean; count?: number }) {
  return (
    <Link href={href} aria-current={active ? "page" : undefined} style={{
      display: "flex", alignItems: "center", gap: 11, padding: "9px 12px", borderRadius: 10, textDecoration: "none",
      fontSize: 14, fontWeight: active ? 700 : 500,
      color: active ? "#FFFFFF" : "#C9DAE4",
      background: active ? "rgba(255,255,255,0.12)" : "transparent",
    }}>
      <Icon size={17} /> {label}
      {!!count && count > 0 && <span title="Pengajuan kasbon menunggu HR" style={pill}>{count}</span>}
    </Link>
  );
}

export default function Sidebar() {
  const pathname = usePathname();
  const { user, organization, logout } = useAuth();
  // G29-3: kasbon asked on the phone, waiting for HR (to decide or to hand over), on "Payroll"; checked on each page
  const [kasbonWaiting, setKasbonWaiting] = useState(0);
  useEffect(() => {
    if (!organization) return;
    hrKasbonApi.brief().then((b) => setKasbonWaiting(b.to_handle)).catch(() => setKasbonWaiting(0));
  }, [organization, pathname]);

  return (
    <aside style={{ width: 236, minHeight: "100vh", background: "var(--midnight)", color: "#FFFFFF", display: "flex",
                    flexDirection: "column", padding: "26px 16px", flexShrink: 0 }}>
      <div style={{ padding: "0 10px", marginBottom: 24 }}><Wordmark size={24} onDark /></div>
      {organization && (
        <div style={{ padding: "10px 12px", background: "rgba(255,255,255,0.08)", borderRadius: 12, marginBottom: 18 }}>
          <div style={{ fontSize: 10.5, color: "var(--on-dark-muted)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 2 }}>
            Perusahaan aktif
          </div>
          <div style={{ fontSize: 13.5, fontWeight: 700 }}>{organization.name}</div>
        </div>
      )}
      <nav aria-label="Menu utama" style={{ flex: 1, display: "flex", flexDirection: "column", gap: 2 }}>
        {GROUPS.map((g) => (
          <div key={g.title} style={{ marginBottom: 10 }}>
            <div style={{ fontSize: 10.5, color: "var(--on-dark-muted)", textTransform: "uppercase", letterSpacing: "0.08em",
                          padding: "4px 12px 4px" }}>{g.title}</div>
            {g.items.map((item) => (
              <NavLink key={item.href} href={item.href} icon={item.icon} label={item.label} active={pathname === item.href}
                       count={item.badge === "kasbon" ? kasbonWaiting : undefined} />
            ))}
          </div>
        ))}
        <div style={{ borderTop: "1px solid rgba(255,255,255,0.12)", paddingTop: 10, marginTop: "auto" }}>
          <NavLink href={SETTINGS_HUB} icon={Settings} label="Pengaturan" active={isSettingsPath(pathname)} />
        </div>
      </nav>
      <div style={{ borderTop: "1px solid rgba(255,255,255,0.12)", paddingTop: 16, marginTop: 12 }}>
        <div style={{ fontSize: 13.5, fontWeight: 700, marginBottom: 2, padding: "0 4px" }}>{user?.full_name}</div>
        <div style={{ fontSize: 12, color: "var(--on-dark-muted)", marginBottom: 8, padding: "0 4px" }}>{user?.email}</div>
        <Link href="/dashboard/akun" style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12.5, fontWeight: 600,
                                              color: "#C9DAE4", textDecoration: "none", padding: "0 4px", marginBottom: 12 }}>
          <KeyRound size={13} /> Akun saya · ubah password
        </Link>
        {/* G30-2: the manual, always one click away (also a card in Pengaturan) */}
        <Link href="/dashboard/panduan" aria-current={pathname === "/dashboard/panduan" ? "page" : undefined}
              style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12.5, fontWeight: 600, textDecoration: "none",
                       color: pathname === "/dashboard/panduan" ? "#FFFFFF" : "#C9DAE4", padding: "0 4px", marginBottom: 12 }}>
          <BookOpen size={13} /> Panduan
        </Link>
        <button onClick={logout} style={{ width: "100%", display: "flex", justifyContent: "center", alignItems: "center", gap: 7,
                                          fontSize: 13, fontWeight: 700, color: "#FFFFFF", background: "rgba(255,255,255,0.10)",
                                          border: "1px solid rgba(255,255,255,0.18)", borderRadius: 10, padding: "9px 0" }}>
          <LogOut size={14} /> Keluar
        </button>
      </div>
    </aside>
  );
}
