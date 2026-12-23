"use client";
// The office sidebar: Midnight, with the active page lifted and counts in Marigold (theme "Arah A", 28 Oct 2026).
// G30-1 (10 Des 2026): grouped (Kerja harian / Gaji / Orang) so it stays short as SeeGaji grows; everything set up
// once (Lokasi, Shift, Pengguna, payroll and cuti settings) lives under one "Pengaturan" (lib/settingsNav.ts).
// G32-1 (15 Des 2026): it folds to a narrow strip of icons, so wide tables (Item manual, Rekap) get the room. The
// Marigold tab on its edge folds / unfolds it; folded, each icon shows its name on hover or keyboard focus, and a
// count becomes a dot. The choice is kept per browser; the layout owns it because the page gets wider too.
// G33-1 (16 Des 2026): the company's own logo in "Perusahaan aktif" (folded: instead of the two letters).
// G38-1 (22 Des 2026): a Staf HR sees only their pages (lib/staff.ts) and no Pengaturan; no kasbon count.
import LogoMark from "@/components/LogoMark";
import Wordmark from "@/components/Wordmark";
import { useAuth } from "@/context/AuthContext";
import { hrKasbonApi } from "@/lib/api/kasbon";                                                // G29-3
import { SETTINGS_HUB, isSettingsPath } from "@/lib/settingsNav";                              // G30-1
import { isStaff, staffMayOpen } from "@/lib/staff";                                           // G38-1
import { BookOpen, CalendarCheck, CalendarOff, ChevronLeft, ChevronRight, ClipboardCheck, ClipboardList, FileSpreadsheet,
         KeyRound, LayoutDashboard, LogOut, Settings, Timer, Truck, Users, Wallet, Zap } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

type Item = { href: string; icon: typeof Wallet; label: string; badge?: "kasbon" };
export const GROUPS: { title: string; items: Item[] }[] = [      // G34-1: also the phone's "Lainnya"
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

/** G38-1: the menu for this role — Staf HR only the pages opened for them, groups left empty dropped. */
export function groupsFor(orgRole: string | null | undefined) {
  if (!isStaff(orgRole)) return GROUPS;
  return GROUPS.map((g) => ({ ...g, items: g.items.filter((x) => staffMayOpen(x.href)) })).filter((g) => g.items.length > 0);
}

const pill: React.CSSProperties = { marginLeft: "auto", background: "var(--marigold)", color: "var(--midnight)",
                                    borderRadius: 999, padding: "0 8px", fontSize: 12, fontWeight: 800 };

/** "PT. Maju Jaya" -> "MA": which company is open, when there is only room for two letters. */
function shortName(name: string): string {
  const words = name.replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter((w) => w && !/^(pt|cv|ud|pd)$/i.test(w));
  return (words[0] ?? name).slice(0, 2).toUpperCase();
}

/** G33-1: on a white tile, because a company logo is made for white paper and would vanish on Midnight. */
function CompanyLogo({ src, maxWidth }: { src: string; maxWidth: number }) {
  return (
    <span style={{ flexShrink: 0, minWidth: 36, height: 36, background: "#FFFFFF", borderRadius: 8, padding: 4, boxSizing: "border-box",
                   display: "inline-flex", alignItems: "center", justifyContent: "center" }}>
      <img src={src} alt="" style={{ maxWidth: maxWidth - 8, maxHeight: 28, display: "block" }} />
    </span>
  );
}

function NavLink({ href, icon: Icon, label, active, count, folded }: { href: string; icon: typeof Wallet; label: string;
                                                                         active: boolean; count?: number; folded: boolean }) {
  const waiting = !!count && count > 0;
  const name = waiting ? `${label}: ${count} pengajuan kasbon menunggu HR` : label;
  return (
    <Link href={href} aria-current={active ? "page" : undefined} aria-label={folded ? name : undefined}
          data-tip={folded ? name : undefined} className="side-link" style={{
      display: "flex", alignItems: "center", gap: 11, padding: folded ? "11px 0" : "9px 12px", borderRadius: 10,
      justifyContent: folded ? "center" : undefined, textDecoration: "none", whiteSpace: "nowrap",
      fontSize: 14, fontWeight: active ? 700 : 500,
      color: active ? "#FFFFFF" : "#C9DAE4",
      background: active ? "rgba(255,255,255,0.12)" : undefined,
    }}>
      <span style={{ position: "relative", display: "inline-flex" }}>
        <Icon size={folded ? 19 : 17} />
        {folded && waiting && <span aria-hidden="true" style={{ position: "absolute", top: -4, right: -5, width: 9, height: 9, borderRadius: 999,
                                                                 background: "var(--marigold)", border: "1.5px solid var(--midnight)" }} />}
      </span>
      {!folded && label}
      {!folded && waiting && <span title="Pengajuan kasbon menunggu HR" style={pill}>{count}</span>}
    </Link>
  );
}

export default function Sidebar({ folded, onToggle }: { folded: boolean; onToggle: () => void }) {
  const pathname = usePathname();
  const { user, organization, logout, orgRole } = useAuth();
  const staff = isStaff(orgRole);                                                             // G38-1
  // G29-3: kasbon asked on the phone, waiting for HR (to decide or to hand over), on "Payroll"; checked on each page
  const [kasbonWaiting, setKasbonWaiting] = useState(0);
  useEffect(() => {
    if (!organization || staff) return;
    hrKasbonApi.brief().then((b) => setKasbonWaiting(b.to_handle)).catch(() => setKasbonWaiting(0));
  }, [organization, pathname, staff]);

  const foot: React.CSSProperties = { display: "flex", alignItems: "center", gap: 6, fontSize: 12.5, fontWeight: 600, textDecoration: "none",
                                      justifyContent: folded ? "center" : undefined, borderRadius: 10,
                                      padding: folded ? "10px 0" : "0 4px", marginBottom: folded ? 2 : 12 };
  const toggleText = folded ? "Buka menu" : "Ciutkan menu";

  return (
    <aside className="side" style={{ width: folded ? 72 : 236, minHeight: "100vh", background: "var(--midnight)", color: "#FFFFFF",
                                     display: "flex", flexDirection: "column", padding: folded ? "26px 12px" : "26px 16px",
                                     flexShrink: 0, position: "relative" }}>
      {/* the tab on the edge: its own strip as high as the page, so it stays in view while scrolling */}
      <div style={{ position: "absolute", top: 0, bottom: 0, left: "100%", width: 0, zIndex: 4 }}>
        <button type="button" className="side-tab" onClick={onToggle} aria-expanded={!folded} aria-controls="menu-utama"
                aria-label={toggleText} title={toggleText}>
          {folded ? <ChevronRight size={15} strokeWidth={3} /> : <ChevronLeft size={15} strokeWidth={3} />}
        </button>
      </div>
      <div style={{ padding: folded ? 0 : "0 10px", marginBottom: 24, display: "flex", justifyContent: folded ? "center" : undefined }}>
        {folded ? <LogoMark size={35} onDark /> : <Wordmark size={24} onDark />}
      </div>
      {organization && (folded ? (
        <div className="side-link" data-tip={`Perusahaan aktif: ${organization.name}`} role="img"
             aria-label={`Perusahaan aktif: ${organization.name}`} style={{
          height: 38, background: "rgba(255,255,255,0.08)", borderRadius: 12, marginBottom: 18, display: "flex", alignItems: "center",
          justifyContent: "center", fontSize: 13, fontWeight: 800 }}>
          {organization.logo ? <CompanyLogo src={organization.logo} maxWidth={46} /> : shortName(organization.name)}
        </div>
      ) : (
        <div style={{ padding: "10px 12px", background: "rgba(255,255,255,0.08)", borderRadius: 12, marginBottom: 18 }}>
          <div style={{ fontSize: 10.5, color: "var(--on-dark-muted)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: organization.logo ? 7 : 2 }}>
            Perusahaan aktif
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            {organization.logo && <CompanyLogo src={organization.logo} maxWidth={74} />}
            <div style={{ fontSize: 13.5, fontWeight: 700, minWidth: 0, overflowWrap: "anywhere" }}>{organization.name}</div>
          </div>
        </div>
      ))}
      <nav id="menu-utama" aria-label="Menu utama" style={{ flex: 1, display: "flex", flexDirection: "column", gap: 2 }}>
        {groupsFor(orgRole).map((g, i) => (
          <div key={g.title} role="group" aria-label={g.title} style={{ marginBottom: 10 }}>
            {folded ? (
              i > 0 && <div style={{ borderTop: "1px solid rgba(255,255,255,0.12)", margin: "0 8px 10px" }} />
            ) : (
              <div style={{ fontSize: 10.5, color: "var(--on-dark-muted)", textTransform: "uppercase", letterSpacing: "0.08em",
                            padding: "4px 12px 4px" }}>{g.title}</div>
            )}
            {g.items.map((item) => (
              <NavLink key={item.href} href={item.href} icon={item.icon} label={item.label} active={pathname === item.href}
                       count={item.badge === "kasbon" ? kasbonWaiting : undefined} folded={folded} />
            ))}
          </div>
        ))}
        <div style={{ borderTop: "1px solid rgba(255,255,255,0.12)", paddingTop: 10, marginTop: "auto" }}>
          <NavLink href={SETTINGS_HUB} icon={Settings} label="Pengaturan" active={isSettingsPath(pathname)} folded={folded} />
        </div>{/* G38-3: Staf HR too (Lokasi, Shift, Pengaturan cuti: only to read) */}
      </nav>
      <div style={{ borderTop: "1px solid rgba(255,255,255,0.12)", paddingTop: folded ? 10 : 16, marginTop: 12 }}>
        {!folded && <>
          <div style={{ fontSize: 13.5, fontWeight: 700, marginBottom: 2, padding: "0 4px" }}>{user?.full_name}</div>
          <div style={{ fontSize: 12, color: "var(--on-dark-muted)", marginBottom: 8, padding: "0 4px", overflowWrap: "anywhere" }}>{user?.email}</div>
        </>}
        <Link href="/dashboard/akun" className={folded ? "side-link" : undefined} aria-label={folded ? `Akun saya: ${user?.full_name ?? ""}` : undefined}
              data-tip={folded ? `Akun saya: ${user?.full_name ?? ""}` : undefined}
              aria-current={pathname === "/dashboard/akun" ? "page" : undefined}
              style={{ ...foot, color: pathname === "/dashboard/akun" ? "#FFFFFF" : "#C9DAE4" }}>
          <KeyRound size={folded ? 18 : 13} /> {!folded && "Akun saya · ubah password"}
        </Link>
        {/* G30-2: the manual, always one click away (also a card in Pengaturan) */}
        <Link href="/dashboard/panduan" aria-current={pathname === "/dashboard/panduan" ? "page" : undefined}
              className={folded ? "side-link" : undefined} aria-label={folded ? "Panduan" : undefined} data-tip={folded ? "Panduan" : undefined}
              style={{ ...foot, color: pathname === "/dashboard/panduan" ? "#FFFFFF" : "#C9DAE4" }}>
          <BookOpen size={folded ? 18 : 13} /> {!folded && "Panduan"}
        </Link>
        <button type="button" onClick={logout} className={folded ? "side-link" : undefined} aria-label={folded ? "Keluar" : undefined}
                data-tip={folded ? "Keluar" : undefined}
                style={{ width: "100%", display: "flex", justifyContent: "center", alignItems: "center", gap: 7, marginTop: folded ? 8 : 0,
                         fontSize: 13, fontWeight: 700, color: "#FFFFFF", background: "rgba(255,255,255,0.10)",
                         border: "1px solid rgba(255,255,255,0.18)", borderRadius: 10, padding: "9px 0" }}>
          <LogOut size={folded ? 17 : 14} /> {!folded && "Keluar"}
        </button>
      </div>
    </aside>
  );
}
