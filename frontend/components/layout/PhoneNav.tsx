"use client";
// =============================================================================
// === frontend/components/layout/PhoneNav.tsx ===
// G34-1 (17 Des 2026): on a phone the sidebar gives way to a slim bar on top (which company is open) and four buttons
// within reach of the thumb. Every other page stays one tap away under "Lainnya" (/dashboard/menu).
// =============================================================================
import Wordmark from "@/components/Wordmark";
import { useAuth } from "@/context/AuthContext";
import { setFullView } from "@/lib/useView";
import { CalendarOff, House, Menu, Users } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS = [
  { href: "/dashboard", icon: House, label: "Beranda" },
  { href: "/dashboard/cuti", icon: CalendarOff, label: "Cuti & Izin" },
  { href: "/dashboard/karyawan", icon: Users, label: "Karyawan" },
  { href: "/dashboard/menu", icon: Menu, label: "Lainnya" },
];

/** The button that stands for a page: its own, else "Lainnya". */
function tabOf(pathname: string): string {
  const own = ["/dashboard", "/dashboard/cuti", "/dashboard/karyawan"].find((p) => p === pathname);
  return own ?? (pathname.startsWith("/dashboard/karyawan/") ? "/dashboard/karyawan" : "/dashboard/menu");
}

export function PhoneTop() {
  const { organization } = useAuth();
  return (
    <header className="phone-top">
      <Wordmark size={18} onDark />
      <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontSize: 12.5,
                     color: "var(--on-dark-muted)" }}>{organization?.name}</span>
    </header>
  );
}

export function PhoneNav() {
  const here = tabOf(usePathname());
  return (
    <nav className="phone-nav" aria-label="Menu utama">
      {TABS.map(({ href, icon: Icon, label }) => (
        <Link key={href} href={href} aria-current={here === href ? "page" : undefined}>
          <Icon size={21} strokeWidth={here === href ? 2.4 : 2} />
          {label}
        </Link>
      ))}
    </nav>
  );
}

/** Above the laptop layout on a phone, so there is always a way back. */
export function BackToPhone() {
  return (
    <button type="button" className="phone-back" onClick={() => setFullView(false)}>Kembali ke tampilan HP</button>
  );
}
