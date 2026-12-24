"use client";
// =============================================================================
// /absen — the worker's clock-in page (G2a, 27 Oct 2026).
//
//   tap Masuk / Pindah lokasi / Pulang -> front camera -> selfie squeezed to
//   ~50 KB -> sent with GPS + accuracy + the phone's time. No signal? The tap
//   is kept on the phone and sent automatically later (same client_id, so a
//   retry never makes a duplicate). The server decides site and flags; this
//   page only shows them.
// =============================================================================
import Wordmark from "@/components/Wordmark";
import {
  ClockKind, ClockResult, TodayView, errorMessage, isNetworkError, workerApi,
} from "@/lib/api/worker";
import {
  PendingTap, blobToDataUrl, dequeue, enqueue, loadQueue, longDateWIB, nearestSite, newClientId,
  pendingToPayload, shrinkSelfie, timeWIB,
} from "@/lib/attendance";
import { tokenStorage } from "@/lib/auth";
import { workerLeaveApi } from "@/lib/api/leave";
import { Briefcase, CalendarOff, ChevronRight, Clock, CloudOff, Fingerprint, Loader2, LogIn, LogOut, MapPin, Navigation, Repeat, Timer, Truck } from "lucide-react";
import { forgotApi } from "@/lib/api/forgot";                                              // G25-5b-2
import MyDays from "@/components/MyDays";                                                  // G27-6
import { latePermitApi } from "@/lib/api/latePermit";                                      // G25-5b-3
import { KASBON_COLOR, KasbonBrief, kasbonApi, kasbonNews } from "@/lib/api/kasbon";       // G29-2
import { rupiah } from "@/lib/format";                                                       // G29-2
import { Wallet } from "lucide-react";                                                       // G29-2
import { FileText } from "lucide-react";                                                     // G42
import { PhoneSlipRow, phoneSlipsApi } from "@/lib/api/phoneSlips";                         // G42
import { productionApi } from "@/lib/api/production";                                    // G26-2
import { teamOvertimeApi } from "@/lib/api/teamOvertime";                                  // G25-1
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

const TODAY_CACHE_KEY = "gajikita_today_cache";
const KIND_LABEL: Record<ClockKind, string> = { in: "Masuk", switch: "Pindah lokasi", out: "Pulang" };

interface Gps { lat: number; lng: number; accuracy: number }
interface Notice { tone: "ok" | "warn" | "error"; text: string }

const NOTICE_COLORS: Record<Notice["tone"], { bg: string; fg: string }> = {
  ok:    { bg: "var(--workshop-lt)", fg: "var(--workshop)" },
  warn:  { bg: "var(--hazard-light)", fg: "var(--hazard-dark)" },
  error: { bg: "var(--danger-light)", fg: "var(--danger)" },
};

function readCache(): TodayView | null {
  try {
    const raw = localStorage.getItem(TODAY_CACHE_KEY);
    return raw ? (JSON.parse(raw) as TodayView) : null;
  } catch {
    return null;
  }
}

export default function AbsenPage() {
  const [today, setToday] = useState<TodayView | null>(null);
  const [offline, setOffline] = useState(false);
  const [gps, setGps] = useState<Gps | null>(null);
  const [gpsProblem, setGpsProblem] = useState<string | null>("Mencari sinyal GPS…");
  const [pending, setPending] = useState<PendingTap[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const kindRef = useRef<ClockKind>("in");
  const flushing = useRef(false);
  const [leaveWaiting, setLeaveWaiting] = useState(0);     // site manager: crew leave requests waiting (G7)
  const [otAnswer, setOtAnswer] = useState(0);             // G25-1: lembur waiting for me (G25-1b: + rencana, decisions)
  const [dlWaiting, setDlWaiting] = useState(0);           // G36-2: tugas luar of my crew waiting for me
  const [operatorOf, setOperatorOf] = useState(0);         // G26-2: the Produksi jenis I fill in
  const [forgotWaiting, setForgotWaiting] = useState(0);   // G25-5b-2: lupa finger of my crew waiting for me
  const [permitWaiting, setPermitWaiting] = useState(0);   // G25-5b-3: izin terlambat of my crew waiting for me
  const [kasbon, setKasbon] = useState<KasbonBrief | null>(null);   // G29-2: switched on? my latest; crew waiting
  const [slip, setSlip] = useState<PhoneSlipRow | null>(null);     // G42: my newest slip on the phone (none = no tile)

  useEffect(() => {
    if (!tokenStorage.getAccess()) return;
    workerLeaveApi.mine().then((m) => setLeaveWaiting(m.to_approve.length)).catch(() => { /* no signal: no badge */ });
    forgotApi.brief().then(setForgotWaiting).catch(() => { /* no signal: no badge */ });               // G25-5b-2
    latePermitApi.brief().then(setPermitWaiting).catch(() => { /* no signal: no badge */ });           // G25-5b-3
    kasbonApi.brief().then(setKasbon).catch(() => { /* no signal: no card */ });                       // G29-2
    phoneSlipsApi.brief().then((b) => setSlip(b.enabled ? b.latest : null)).catch(() => { /* no tile */ });   // G42
    teamOvertimeApi.brief().then((b) => {
      setOtAnswer(b.to_answer + (b.to_join ?? 0) + (b.to_decide ?? 0) + (b.to_verify ?? 0));
      setDlWaiting(b.to_dl ?? 0);                                                                    // G36-2: its own card
    })
      .catch(() => { /* no signal: no badge */ });
    productionApi.brief().then(setOperatorOf).catch(() => { /* no signal: no card */ });              // G26-2
  }, []);

  // ── today's state from the server (or the last copy when there's no signal) ──
  const refresh = useCallback(async () => {
    try {
      const data = await workerApi.today();
      if (data.must_change_pin) { window.location.href = "/absen/pin"; return; }
      setToday(data);
      setOffline(false);
      try { localStorage.setItem(TODAY_CACHE_KEY, JSON.stringify(data)); } catch { /* ignore */ }
    } catch (err) {
      if (isNetworkError(err)) {
        setOffline(true);
        setToday((cur) => cur ?? readCache());
      } else {
        setNotice({ tone: "error", text: errorMessage(err, "Data absen tidak bisa dimuat.") });
      }
    }
  }, []);

  // ── send taps that were kept on the phone ──
  const flush = useCallback(async () => {
    if (flushing.current) return;
    flushing.current = true;
    try {
      let sent = 0;
      for (const tap of loadQueue()) {
        try {
          await workerApi.clock(await pendingToPayload(tap));
          dequeue(tap.client_id);
          sent += 1;
        } catch (err) {
          if (isNetworkError(err)) break;            // still no signal: try again later
          dequeue(tap.client_id);                     // refused by the server: don't retry forever
          setNotice({ tone: "error", text: errorMessage(err, "Satu absen yang tersimpan ditolak server.") });
        }
      }
      setPending(loadQueue());
      if (sent > 0) {
        setNotice({ tone: "ok", text: `${sent} absen yang tersimpan sudah terkirim.` });
        await refresh();
      }
    } finally {
      flushing.current = false;
    }
  }, [refresh]);

  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/karyawan"; return; }
    setPending(loadQueue());
    refresh().then(flush);
    const onOnline = () => { flush(); };
    window.addEventListener("online", onOnline);
    const timer = window.setInterval(() => { if (loadQueue().length) flush(); }, 30000);
    return () => { window.removeEventListener("online", onOnline); window.clearInterval(timer); };
  }, [refresh, flush]);

  // G25-0: "Absen lewat HP" off = the machine is the clock: no Masuk / Pulang, no GPS asked (null = not known yet)
  const clockMode = today ? today.phone_clock !== false : null;

  // ── live GPS while the page is open ──
  useEffect(() => {
    if (clockMode !== true) return;                                         // G25-0: only when taps come from here
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setGpsProblem("HP ini tidak bisa membaca lokasi di halaman ini (perlu https).");
      return;
    }
    const id = navigator.geolocation.watchPosition(
      (pos) => {
        setGps({ lat: pos.coords.latitude, lng: pos.coords.longitude, accuracy: pos.coords.accuracy });
        setGpsProblem(null);
      },
      (err) => {
        setGpsProblem(err.code === err.PERMISSION_DENIED
          ? "Izin lokasi ditolak. Aktifkan izin lokasi untuk browser ini, lalu muat ulang halaman."
          : "Mencari sinyal GPS… Coba di tempat terbuka.");
      },
      { enableHighAccuracy: true, maximumAge: 10000, timeout: 20000 },
    );
    return () => navigator.geolocation.clearWatch(id);
  }, [clockMode]);

  // ── a tap ──
  const startTap = (kind: ClockKind) => {
    kindRef.current = kind;
    setNotice(null);
    fileRef.current?.click();
  };

  const onPhoto = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";                               // allow the same photo flow again
    if (!file) return;
    setBusy(true);
    const kind = kindRef.current;
    const tap: PendingTap = {
      client_id: newClientId(), kind,
      latitude: gps?.lat ?? null, longitude: gps?.lng ?? null, accuracy: gps?.accuracy ?? null,
      phone_time: new Date().toISOString(), selfie: null,
    };
    let selfie: Blob;
    try {
      selfie = await shrinkSelfie(file);
    } catch {
      // A photo the browser can't read (e.g. HEIC on a Mac) is NOT "no signal": say so, queue nothing.
      setNotice({ tone: "error", text: "Foto tidak bisa dibaca. Ambil foto lagi (format JPG/PNG)." });
      setBusy(false);
      return;
    }
    try {
      const res: ClockResult = await workerApi.clock({ ...tap, queued: false, selfie });
      const review = res.event.flags.length > 0;
      setNotice({ tone: review ? "warn" : "ok", text: res.message });
      await refresh();
    } catch (err) {
      if (isNetworkError(err)) {
        enqueue({ ...tap, selfie: selfie ? await blobToDataUrl(selfie) : null });
        setPending(loadQueue());
        setNotice({ tone: "warn", text: `Tidak ada sinyal. ${KIND_LABEL[kind]} disimpan di HP dan dikirim otomatis saat ada sinyal.` });
      } else {
        setNotice({ tone: "error", text: errorMessage(err, "Absen gagal. Coba lagi.") });
      }
    } finally {
      setBusy(false);
    }
  };

  const logout = () => {
    if (pending.length && !window.confirm("Masih ada absen yang belum terkirim. Tetap keluar?")) return;
    workerApi.logout();
    window.location.href = "/karyawan";
  };

  // ── what to show ──
  if (!today) {
    return (
      <div style={{ paddingTop: 80, textAlign: "center", color: "var(--steel)" }}>
        {offline ? "Tidak ada sinyal. Buka lagi saat ada sinyal." : <Loader2 size={22} style={{ animation: "spin 1s linear infinite" }} />}
      </div>
    );
  }

  const lastPending = pending.length ? pending[pending.length - 1] : null;
  const clockedIn = lastPending ? lastPending.kind !== "out" : today.clocked_in;
  const lastServer = today.events.length ? today.events[today.events.length - 1] : null;
  const near = gps ? nearestSite(today.sites, gps.lat, gps.lng) : null;
  const unfencedOnly = today.sites.length > 0 && today.sites.every((s) => s.kind === "vessel" || s.kind === "none");

  let status: string;
  if (lastPending) status = `${KIND_LABEL[lastPending.kind]} ${timeWIB(lastPending.phone_time)} (menunggu sinyal)`;
  else if (lastServer) status = `${lastServer.kind_label} ${timeWIB(lastServer.occurred_at)}${lastServer.site ? ` di ${lastServer.site.name}` : ""}`;
  else status = "Belum absen hari ini";

  return (
    <div>
      {/* header: Midnight, as in the "Arah A" design */}
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "18px 20px 20px", marginBottom: 14 }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <Wordmark size={20} onDark />
          <span style={{ display: "flex", gap: 8, alignItems: "center" }}>
          {/* G30-2: the worker's guide */}
          <Link href="/absen/panduan" style={{ background: "rgba(255,255,255,0.12)", color: "#FFFFFF", borderRadius: 10,
                                               padding: "7px 12px", fontSize: 13, fontWeight: 600, textDecoration: "none" }}>Panduan</Link>
          <button onClick={logout} aria-label="Keluar"
                  style={{ background: "rgba(255,255,255,0.12)", border: "none", color: "#FFFFFF", borderRadius: 10,
                           padding: "7px 12px", fontSize: 13, fontWeight: 600 }}>
            <LogOut size={14} style={{ verticalAlign: "-2px" }} /> Keluar
          </button>
          </span>
        </div>
        <div style={{ fontSize: 13, color: "var(--on-dark-muted)", marginTop: 16 }}>{longDateWIB()}</div>
        <div style={{ fontSize: 23, fontWeight: 800, letterSpacing: "-0.01em", marginTop: 2 }}>{today.employee.full_name}</div>
        <div className="mono" style={{ fontSize: 13, color: "var(--on-dark-muted)" }}>
          {today.employee.employee_no}{today.shift ? ` · Shift ${today.shift.name} ${today.shift.start}–${today.shift.end}` : ""}
        </div>
        {clockMode !== false && (
          <div style={{ marginTop: 14, fontSize: 14.5, fontWeight: 700, background: "rgba(255,255,255,0.10)", borderRadius: 10, padding: "9px 12px" }}>
            {status}
          </div>
        )}
        {offline && (
          <div style={{ marginTop: 8, fontSize: 13, color: "var(--marigold)" }}>
            <CloudOff size={14} style={{ verticalAlign: "-2px" }} /> Tidak ada sinyal, menampilkan data terakhir.
          </div>
        )}
      </div>

      {clockMode === false ? (
        <div className="card" style={{ padding: 16, marginBottom: 14, fontSize: 14, lineHeight: 1.5 }}>
          <div style={{ fontWeight: 700, marginBottom: 2 }}>Absen lewat mesin finger</div>
          <div style={{ color: "var(--steel)" }}>Masuk dan pulang tetap di mesin finger. Di HP ini Anda bisa mengajukan cuti dan izin.</div>
        </div>
      ) : (
      <>
      {/* GPS */}
      <div className="card" style={{ padding: 16, marginBottom: 14, display: "flex", gap: 12, alignItems: "flex-start" }}>
        <Navigation size={18} style={{ marginTop: 2, color: gps ? "var(--workshop)" : "var(--steel)" }} />
        <div style={{ fontSize: 14, lineHeight: 1.5 }}>
          {gps ? (
            <>
              <div>GPS akurat ±{Math.round(gps.accuracy)} m{gps.accuracy > 100 ? " (kurang akurat, coba di tempat terbuka)" : ""}</div>
              {near && (
                <div style={{ color: near.inside ? "var(--workshop)" : "var(--hazard-dark)", fontWeight: 600 }}>
                  <MapPin size={14} style={{ verticalAlign: "-2px" }} />{" "}
                  {near.inside ? "Di dalam area" : "Di luar area"} {near.site.name}
                  {" "}({Math.round(near.distance)} m dari titik, radius {near.site.radius_m} m)
                </div>
              )}
              {!near && unfencedOnly && <div style={{ color: "var(--steel)" }}>Lokasi kerja Anda tanpa batas area.</div>}
            </>
          ) : (
            <div style={{ color: "var(--steel)" }}>{gpsProblem}</div>
          )}
        </div>
      </div>

      {/* the buttons */}
      <input ref={fileRef} type="file" accept="image/*" capture="user" onChange={onPhoto} style={{ display: "none" }} />
      {!clockedIn ? (
        <button className="btn-marigold" disabled={busy} onClick={() => startTap("in")}
                style={{ width: "100%", justifyContent: "center", padding: "28px 0", fontSize: 23, borderRadius: 20, marginBottom: 10 }}>
          {busy ? <Loader2 size={22} style={{ animation: "spin 1s linear infinite" }} /> : <LogIn size={22} />} MASUK
        </button>
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginBottom: 10 }}>
          <button className="btn-ghost" disabled={busy} onClick={() => startTap("switch")}
                  style={{ padding: "20px 0", fontSize: 15, display: "flex", alignItems: "center", justifyContent: "center", gap: 6 }}>
            <Repeat size={18} /> PINDAH LOKASI
          </button>
          <button className="btn-rust" disabled={busy} onClick={() => startTap("out")}
                  style={{ padding: "20px 0", fontSize: 17, justifyContent: "center" }}>
            {busy ? <Loader2 size={20} style={{ animation: "spin 1s linear infinite" }} /> : <LogOut size={20} />} PULANG
          </button>
        </div>
      )}
      <p style={{ fontSize: 12.5, color: "var(--steel)", textAlign: "center", margin: "0 0 14px" }}>
        Setelah menekan tombol, kamera depan terbuka untuk selfie.
      </p>
      </>
      )}

      {/* G27-6: my pay period and my days, the same codes HR sees; a missing tap opens Lupa finger filled in */}
      <MyDays />

      {/* lembur (G25-1): orders to answer; an atasan orders lembur for his crew */}
      <Link href="/absen/lembur" className="card" style={{ padding: "14px 16px", marginBottom: 10, display: "flex", alignItems: "center",
                                                      gap: 12, textDecoration: "none", color: "var(--ink)" }}>
        <Timer size={20} style={{ color: "var(--midnight)" }} />
        <div style={{ flexGrow: 1 }}>
          <div style={{ fontWeight: 700, fontSize: 15 }}>Lembur</div>
          <div style={{ fontSize: 13, color: "var(--steel)" }}>Rencana lembur dan lembur Anda</div>
        </div>
        {otAnswer > 0 && (
          <span style={{ background: "var(--marigold)", color: "var(--midnight)", borderRadius: 999, padding: "2px 10px",
                         fontWeight: 800, fontSize: 13 }}>{otAnswer} menunggu Anda</span>
        )}
        <ChevronRight size={18} style={{ color: "var(--steel)" }} />
      </Link>

      {/* tugas luar (G36-2): its own card, it used to hide inside Lembur */}
      <Link href="/absen/tugas-luar" className="card" style={{ padding: "14px 16px", marginBottom: 10, display: "flex", alignItems: "center",
                                                          gap: 12, textDecoration: "none", color: "var(--ink)" }}>
        <Briefcase size={20} style={{ color: "var(--midnight)" }} />
        <div style={{ flexGrow: 1 }}>
          <div style={{ fontWeight: 700, fontSize: 15 }}>Tugas luar (DL)</div>
          <div style={{ fontSize: 13, color: "var(--steel)" }}>Dinas di luar: belanja alat, antar dokumen</div>
        </div>
        {dlWaiting > 0 && (
          <span style={{ background: "var(--marigold)", color: "var(--midnight)", borderRadius: 999, padding: "2px 10px",
                         fontWeight: 800, fontSize: 13 }}>{dlWaiting} perlu disetujui</span>
        )}
        <ChevronRight size={18} style={{ color: "var(--steel)" }} />
      </Link>

      {/* produksi (G26-2): only for the operators HR named in Pengaturan payroll */}
      {operatorOf > 0 && (
        <Link href="/absen/produksi" className="card" style={{ padding: "14px 16px", marginBottom: 10, display: "flex", alignItems: "center",
                                                         gap: 12, textDecoration: "none", color: "var(--ink)" }}>
          <Truck size={20} style={{ color: "var(--midnight)" }} />
          <div style={{ flexGrow: 1 }}>
            <div style={{ fontWeight: 700, fontSize: 15 }}>Produksi</div>
            <div style={{ fontSize: 13, color: "var(--steel)" }}>Catat kubikasi / bongkar semen per hari</div>
          </div>
          <ChevronRight size={18} style={{ color: "var(--steel)" }} />
        </Link>
      )}

      {/* lupa finger (G25-5b-2) */}
      <Link href="/absen/finger" className="card" style={{ padding: "14px 16px", marginBottom: 10, display: "flex", alignItems: "center",
                                                      gap: 12, textDecoration: "none", color: "var(--ink)" }}>
        <Fingerprint size={20} style={{ color: "var(--midnight)" }} />
        <div style={{ flexGrow: 1 }}>
          <div style={{ fontWeight: 700, fontSize: 15 }}>Lupa finger</div>
          <div style={{ fontSize: 13, color: "var(--steel)" }}>Ajukan tap masuk / pulang yang terlewat</div>
        </div>
        {forgotWaiting > 0 && (
          <span style={{ background: "var(--marigold)", color: "var(--midnight)", borderRadius: 999, padding: "2px 10px",
                         fontWeight: 800, fontSize: 13 }}>{forgotWaiting} perlu disetujui</span>
        )}
        <ChevronRight size={18} style={{ color: "var(--steel)" }} />
      </Link>

      {/* izin terlambat (G25-5b-3) */}
      <Link href="/absen/terlambat" className="card" style={{ padding: "14px 16px", marginBottom: 10, display: "flex", alignItems: "center",
                                                         gap: 12, textDecoration: "none", color: "var(--ink)" }}>
        <Clock size={20} style={{ color: "var(--midnight)" }} />
        <div style={{ flexGrow: 1 }}>
          <div style={{ fontWeight: 700, fontSize: 15 }}>Izin terlambat</div>
          <div style={{ fontSize: 13, color: "var(--steel)" }}>Ajukan sebelum datang, disetujui atasan</div>
        </div>
        {permitWaiting > 0 && (
          <span style={{ background: "var(--marigold)", color: "var(--midnight)", borderRadius: 999, padding: "2px 10px",
                         fontWeight: 800, fontSize: 13 }}>{permitWaiting} perlu disetujui</span>
        )}
        <ChevronRight size={18} style={{ color: "var(--steel)" }} />
      </Link>

      {/* kasbon (G29-2): only once the company switched it on, or while he has one to follow */}
      {kasbon && (kasbon.enabled || kasbon.latest || kasbon.to_decide > 0) && (
        <Link href="/absen/kasbon" className="card" style={{ padding: "14px 16px", marginBottom: 10, display: "flex", alignItems: "center",
                                                        gap: 12, textDecoration: "none", color: "var(--ink)" }}>
          <Wallet size={20} style={{ color: "var(--midnight)" }} />
          <div style={{ flexGrow: 1, minWidth: 0 }}>
            <div style={{ fontWeight: 700, fontSize: 15 }}>Kasbon</div>
            {kasbon.latest ? (
              <div style={{ fontSize: 13, color: KASBON_COLOR[kasbon.latest.status] ?? "var(--steel)" }}>
                {rupiah(kasbon.latest.amount)} · {kasbonNews(kasbon.latest)}</div>
            ) : (
              <div style={{ fontSize: 13, color: "var(--steel)" }}>Ajukan kasbon, dipotong dari gaji</div>
            )}
          </div>
          {kasbon.to_decide > 0 && (
            <span style={{ background: "var(--marigold)", color: "var(--midnight)", borderRadius: 999, padding: "2px 10px",
                           fontWeight: 800, fontSize: 13 }}>{kasbon.to_decide} perlu disetujui</span>
          )}
          <ChevronRight size={18} style={{ color: "var(--steel)" }} />
        </Link>
      )}

      {/* slip gaji (G42): once the company switched it on and a locked payroll's slip is on the phone */}
      {slip && (
        <Link href="/absen/slip" className="card" style={{ padding: "14px 16px", marginBottom: 10, display: "flex", alignItems: "center",
                                                       gap: 12, textDecoration: "none", color: "var(--ink)" }}>
          <FileText size={20} style={{ color: "var(--midnight)" }} />
          <div style={{ flexGrow: 1, minWidth: 0 }}>
            <div style={{ fontWeight: 700, fontSize: 15 }}>Slip gaji</div>
            <div style={{ fontSize: 13, color: "var(--steel)" }}>{slip.name} sudah ada</div>
          </div>
          {slip.new && <span style={{ background: "var(--marigold)", color: "var(--midnight)", borderRadius: 999, padding: "2px 10px",
                                      fontWeight: 800, fontSize: 13 }}>Baru</span>}
          <ChevronRight size={18} style={{ color: "var(--steel)" }} />
        </Link>
      )}

      {/* cuti / izin (G7) */}
      <Link href="/absen/cuti" className="card" style={{ padding: "14px 16px", marginBottom: 14, display: "flex", alignItems: "center",
                                                    gap: 12, textDecoration: "none", color: "var(--ink)" }}>
        <CalendarOff size={20} style={{ color: "var(--midnight)" }} />
        <div style={{ flexGrow: 1 }}>
          <div style={{ fontWeight: 700, fontSize: 15 }}>Cuti & izin</div>
          <div style={{ fontSize: 13, color: "var(--steel)" }}>Ajukan cuti, sakit atau izin</div>
        </div>
        {leaveWaiting > 0 && (
          <span style={{ background: "var(--marigold)", color: "var(--midnight)", borderRadius: 999, padding: "2px 10px",
                         fontWeight: 800, fontSize: 13 }}>{leaveWaiting} perlu disetujui</span>
        )}
        <ChevronRight size={18} style={{ color: "var(--steel)" }} />
      </Link>

      {notice && (
        <div style={{ background: NOTICE_COLORS[notice.tone].bg, color: NOTICE_COLORS[notice.tone].fg, padding: "12px 14px",
                      borderRadius: 6, fontSize: 14, fontWeight: 600, marginBottom: 14 }}>{notice.text}</div>
      )}

      {pending.length > 0 && (
        <div className="card" style={{ padding: 16, marginBottom: 14, borderColor: "var(--hazard)" }}>
          <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6 }}>
            <CloudOff size={15} style={{ verticalAlign: "-2px" }} /> {pending.length} absen menunggu sinyal
          </div>
          {pending.map((t) => (
            <div key={t.client_id} style={{ fontSize: 13.5, color: "var(--ink-soft)" }}>
              {KIND_LABEL[t.kind]} · {timeWIB(t.phone_time)}
            </div>
          ))}
          <button className="btn-ghost" onClick={() => flush()} style={{ marginTop: 10, padding: "6px 12px", fontSize: 13 }}>
            Kirim sekarang
          </button>
        </div>
      )}

      {/* today's taps (G25-0: not when the machine is the clock; its taps arrive with the import) */}
      <div className="card" style={{ padding: 16, display: clockMode === false ? "none" : undefined }}>
        <div className="label" style={{ marginBottom: 10 }}>Absen hari ini</div>
        {today.events.length === 0 ? (
          <div style={{ fontSize: 14, color: "var(--steel)" }}>Belum ada.</div>
        ) : (
          today.events.map((ev) => (
            <div key={ev.id} style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 14.5 }}>
                <span style={{ fontWeight: 600 }}>{ev.kind_label}</span>
                <span className="mono">{timeWIB(ev.occurred_at)}</span>
              </div>
              <div style={{ fontSize: 13, color: "var(--steel)" }}>
                {ev.site ? ev.site.name : "Lokasi tidak diketahui"}
                {ev.distance_m !== null ? ` · ${ev.distance_m} m` : ""}
                {ev.accuracy_m !== null ? ` · GPS ±${Math.round(ev.accuracy_m)} m` : ""}
              </div>
              {ev.flag_labels.length > 0 && (
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 6 }}>
                  {ev.flag_labels.map((f) => <span key={f} className="pill soon">{f}</span>)}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
