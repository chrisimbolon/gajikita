"use client";
// =============================================================================
// /email-baru?t=<token> — G37-2 (21 Des 2026): confirm a new login e-mail. The link comes by e-mail to the NEW
// address, works once and for 72 hours. Opening the page changes nothing (mail scanners open links too); only the
// button does. Afterwards every device is signed out and the person logs in with the new e-mail.
// =============================================================================
import Wordmark from "@/components/Wordmark";
import { ConfirmInfo, confirmApi } from "@/lib/api/emailChange";
import { CheckCircle2, Loader2, Mail } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

function message(err: unknown, fallback: string): string {
  const e = err as { response?: { data?: { message?: string } } };
  if (!e?.response) return "Tidak bisa terhubung ke server. Periksa koneksi lalu coba lagi.";
  return e.response.data?.message || fallback;
}

const strong: React.CSSProperties = { color: "var(--ink)" };

export default function NewEmailPage() {
  const [token, setToken] = useState("");
  const [info, setInfo] = useState<ConfirmInfo | null>(null);
  const [dead, setDead] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");

  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("t") || "";
    setToken(t);
    if (!t) { setDead("Tautan tidak lengkap. Buka lagi tautan dari email Anda."); return; }
    confirmApi.info(t).then(setInfo).catch((err) => setDead(message(err, "Tautan ini tidak bisa dipakai.")));
  }, []);

  const confirm = async () => {
    setBusy(true);
    try { setDone((await confirmApi.confirm(token)).email); }
    catch (err) { setDead(message(err, "Gagal menyimpan. Coba lagi.")); }
    finally { setBusy(false); }
  };

  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", padding: 24 }}>
      <div style={{ width: "100%", maxWidth: 420 }}>
        <div style={{ display: "flex", justifyContent: "center", marginBottom: 24 }}><Wordmark size={26} /></div>
        <div className="card">
          {done ? (
            <>
              <h1 className="display" style={{ fontSize: 22, marginBottom: 8, textTransform: "none", display: "flex", alignItems: "center", gap: 8 }}>
                <CheckCircle2 size={22} style={{ color: "var(--workshop)" }} /> Email login diganti</h1>
              <p style={{ fontSize: 14, color: "var(--steel)", marginBottom: 18 }}>
                Mulai sekarang login dengan email <b style={strong}>{done}</b> dan password yang sama.
                Semua perangkat sudah dikeluarkan, jadi login lagi ya.</p>
              <Link href="/login" className="btn-rust" style={{ width: "100%", padding: "11px 0" }}>Ke halaman login</Link>
            </>
          ) : dead ? (
            <>
              <h1 className="display" style={{ fontSize: 22, marginBottom: 8, textTransform: "none" }}>Tautan tidak bisa dipakai</h1>
              <p style={{ fontSize: 14, color: "var(--steel)", marginBottom: 14 }}>{dead}</p>
              <Link href="/login" style={{ fontSize: 13.5, fontWeight: 600 }}>Ke halaman login</Link>
            </>
          ) : !info ? (
            <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} />
          ) : (
            <>
              <h1 className="display" style={{ fontSize: 22, marginBottom: 6, textTransform: "none" }}>Konfirmasi email baru</h1>
              <p style={{ fontSize: 14, color: "var(--steel)", marginBottom: 14 }}>
                Halo <b style={strong}>{info.full_name}</b>
                {info.organization ? <>, akun SeeGaji Anda di <b style={strong}>{info.organization}</b></> : ""}.
                Email login akan diganti:</p>
              <div style={{ background: "var(--paper)", borderRadius: 10, padding: "10px 14px", fontSize: 14, marginBottom: 14 }}>
                <div style={{ color: "var(--steel)" }}>Dari <b style={strong}>{info.old_email}</b></div>
                <div style={{ marginTop: 2 }}>Menjadi <b style={strong}>{info.new_email}</b></div>
              </div>
              <p style={{ fontSize: 12.5, color: "var(--steel)", marginBottom: 16 }}>
                Password tidak berubah. Setelah dikonfirmasi, semua perangkat keluar dan Anda login lagi dengan email baru.
                Tidak merasa meminta? Tutup saja halaman ini; tidak ada yang berubah.</p>
              <button className="btn-rust" onClick={confirm} disabled={busy} style={{ width: "100%", padding: "11px 0" }}>
                {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Mail size={16} />} Ya, ganti email saya
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
