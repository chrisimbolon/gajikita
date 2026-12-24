"use client";
import { BackToPhone, PhoneNav, PhoneTop } from "@/components/layout/PhoneNav";              // G34-1
import Sidebar from "@/components/layout/Sidebar";
import { useAuth } from "@/context/AuthContext";
import { useView } from "@/lib/useView";                                                     // G34-1
import { VIEW_ONLY_AREAS, isStaff, pageArea, staffHome, staffLevel, staffMayOpen } from "@/lib/staff";   // G38-1, G39-2
import { ReadOnlyNote } from "@/components/StaffReadOnly";                                   // G39-2
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

// G32-1: the folded sidebar is remembered per browser; without a choice yet it starts folded on a small screen
const FOLD_KEY = "seegaji.sidebar";
function startFolded(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const kept = localStorage.getItem(FOLD_KEY);
    if (kept) return kept === "folded";
  } catch { /* no storage: the screen decides */ }
  return window.innerWidth < 900;
}

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const { user, loading, unreachable, retry, orgRole, accessRole } = useAuth();
  const staff = isStaff(orgRole);                                                            // G38-1
  const router = useRouter();
  const pathname = usePathname();
  const view = useView();                                                                    // G34-1
  const phone = view === "phone";
  // read once; the first paint is the loading screen below, so server and browser never disagree about it
  const [folded, setFolded] = useState(startFolded);
  const toggle = () => {
    const next = !folded;
    setFolded(next);
    try { localStorage.setItem(FOLD_KEY, next ? "folded" : "open"); } catch { /* fine: only not remembered */ }
  };
  // G22-1: a temporary password is changed before anything else
  const mustChange = !!user?.must_change_password && pathname !== "/dashboard/akun";

  useEffect(() => {
    if (!loading && !user && !unreachable) router.replace("/login");
    // Workers have their own phone page; the office dashboard isn't for them.
    if (!loading && user?.role === "employee") router.replace("/absen");
    if (!loading && mustChange) router.replace("/dashboard/akun");
    // G39-2: after login everyone lands on Ringkasan; a role without it goes to its first page (never a spinner)
    if (!loading && user && !mustChange && staff && pathname === "/dashboard" && !staffMayOpen("/dashboard")) {
      router.replace(staffHome());
    }
  }, [loading, user, unreachable, router, mustChange, staff, pathname]);

  if (!loading && unreachable && !user) {                                                        // G33-4
    return (
      <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", padding: 24 }}>
        <div className="card" style={{ maxWidth: 380, textAlign: "center" }}>
          <div style={{ fontWeight: 800, color: "var(--midnight)", marginBottom: 6 }}>Tidak bisa terhubung ke server</div>
          <div style={{ fontSize: 14, color: "var(--steel)", marginBottom: 14 }}>Periksa koneksi internet. Anda tidak perlu masuk lagi.</div>
          <button className="btn-rust" onClick={retry} style={{ margin: "0 auto" }}>Coba lagi</button>
        </div>
      </div>
    );
  }
  // G38-3a: no more "(staff && pathname === '/dashboard')" here: Ringkasan is open to Staf HR since G38-3, and the
  // redirect that used to take her away was removed, so that test kept her on this spinner forever.
  if (loading || !user || user.role === "employee" || mustChange) {
    return (
      <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--steel)" }}>
        <Loader2 size={20} style={{ animation: "spin 1s linear infinite" }} />
      </div>
    );
  }

  return (
    <>
    {view === "full" && <BackToPhone />}
    {/* G34-1: <main> keeps its place in both layouts, so turning the phone never throws away what was typed */}
    <div style={phone ? undefined : { display: "flex" }}>
      {phone ? <PhoneTop /> : <Sidebar folded={folded} onToggle={toggle} />}
      {/* folded: the 164 px the menu gives up go to the page. minWidth 0: a wide table scrolls in its own box
          instead of pushing the whole page sideways */}
      <main className={phone ? "phone-main" : undefined}
            style={phone ? undefined : { flex: 1, minWidth: 0, padding: "32px 40px", maxWidth: folded ? 1264 : 1100 }}>
        {staff && !staffMayOpen(pathname) ? (                                                   /* G38-1, G39-2 */
          <div className="card" style={{ maxWidth: 460 }}>
            <div style={{ fontWeight: 800, color: "var(--midnight)", marginBottom: 6 }}>Halaman ini tidak dibuka untuk peran Anda</div>
            <div style={{ fontSize: 14, color: "var(--steel)", marginBottom: 14 }}>
              Peran «{accessRole ?? "Staf HR"}» tidak membuka halaman ini. Pemilik atau Admin mengaturnya di
              Pengaturan → Akses pengguna. Gaji dan uang selalu hanya untuk HR.
            </div>
            <Link href={staffHome()} className="btn-rust" style={{ display: "inline-flex" }}>Ke halaman saya</Link>
          </div>
        ) : (
          <>
            {staff && (() => {                                                                  /* G39-2: «Lihat» */
              const area = pageArea(pathname);
              return area && !VIEW_ONLY_AREAS.has(area) && staffLevel(area) === "view"
                ? <ReadOnlyNote what="halaman ini" /> : null;
            })()}
            {children}
          </>
        )}
      </main>
      {phone && <PhoneNav />}
    </div>
    </>
  );
}
