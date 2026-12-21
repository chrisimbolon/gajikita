"use client";
// =============================================================================
// /undangan?t=<token> — G37-1 (21 Des 2026): an invited office user chooses their own password (Pengguna v2).
// The link comes by e-mail, works once and for 72 hours. Nobody else ever sees this password; afterwards the person
// logs in at /login with their e-mail. A dead link says so calmly and who to ask.
// =============================================================================
import Wordmark from "@/components/Wordmark";
import { InviteInfo, inviteApi } from "@/lib/api/invite";
import { CheckCircle2, KeyRound, Loader2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

function message(err: unknown, fallback: string): { text: string; field?: string } {
  const e = err as { response?: { data?: { message?: string; errors?: Record<string, string[]> } } };
  if (!e?.response) return { text: "Tidak bisa terhubung ke server. Periksa koneksi lalu coba lagi." };
  const field = e.response.data?.errors?.password;
  if (field) return { text: field.join(" "), field: "password" };
  return { text: e.response.data?.message || fallback };
}

export default function InvitePage() {
  const [token, setToken] = useState("");
  const [info, setInfo] = useState<InviteInfo | null>(null);
  const [dead, setDead] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");

  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("t") || "";
    setToken(t);
    if (!t) { setDead("Tautan undangan tidak lengkap. Buka lagi tautan dari email Anda."); return; }
    inviteApi.info(t).then(setInfo).catch((err) => setDead(message(err, "Tautan ini tidak bisa dipakai.").text));
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (pw !== pw2) { setError("Kedua password belum sama."); return; }
    setBusy(true);
    try {
      const res = await inviteApi.accept(token, pw);
      setDone(res.email);
    } catch (err) {
      const m = message(err, "Gagal menyimpan. Coba lagi.");
      if (m.field) setError(m.text); else setDead(m.text);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", padding: 24 }}>
      <div style={{ width: "100%", maxWidth: 400 }}>
        <div style={{ display: "flex", justifyContent: "center", marginBottom: 24 }}><Wordmark size={26} /></div>
        <div className="card">
          {done ? (
            <>
              <h1 className="display" style={{ fontSize: 22, marginBottom: 8, textTransform: "none", display: "flex", alignItems: "center", gap: 8 }}>
                <CheckCircle2 size={22} style={{ color: "var(--workshop)" }} /> Password tersimpan</h1>
              <p style={{ fontSize: 14, color: "var(--steel)", marginBottom: 18 }}>
                Mulai sekarang login dengan email <b style={{ color: "var(--ink)" }}>{done}</b> dan password yang baru Anda buat.</p>
              <Link href="/login" className="btn-rust" style={{ width: "100%", padding: "11px 0" }}>Ke halaman login</Link>
            </>
          ) : dead ? (
            <>
              <h1 className="display" style={{ fontSize: 22, marginBottom: 8, textTransform: "none" }}>Undangan tidak bisa dipakai</h1>
              <p style={{ fontSize: 14, color: "var(--steel)", marginBottom: 14 }}>{dead}</p>
              <Link href="/login" style={{ fontSize: 13.5, fontWeight: 600 }}>Sudah punya password? Login</Link>
            </>
          ) : !info ? (
            <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} />
          ) : (
            <form onSubmit={save}>
              <h1 className="display" style={{ fontSize: 22, marginBottom: 6, textTransform: "none" }}>Buat password Anda</h1>
              <p style={{ fontSize: 14, color: "var(--steel)", marginBottom: 18 }}>
                Halo <b style={{ color: "var(--ink)" }}>{info.full_name}</b>, Anda diundang membuka SeeGaji untuk{" "}
                <b style={{ color: "var(--ink)" }}>{info.organization}</b> sebagai <b style={{ color: "var(--ink)" }}>{info.role_label}</b>.
                Login nanti dengan email <b style={{ color: "var(--ink)" }}>{info.email}</b>.</p>
              <input type="email" value={info.email} autoComplete="username" readOnly hidden />
              <label className="label" htmlFor="pw">Password baru</label>
              <input id="pw" className="input" type="password" autoComplete="new-password" required value={pw}
                     onChange={(e) => setPw(e.target.value)} style={{ marginBottom: 12 }} />
              <label className="label" htmlFor="pw2">Ulangi password</label>
              <input id="pw2" className="input" type="password" autoComplete="new-password" required value={pw2}
                     onChange={(e) => setPw2(e.target.value)} />
              <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "8px 0 14px" }}>
                Minimal 8 karakter, jangan sama dengan email atau nama. Jangan berikan ke siapa pun.</div>
              {error && <div style={{ background: "var(--danger-light)", color: "var(--danger)", padding: "10px 14px", borderRadius: 6,
                                      fontSize: 13, marginBottom: 14 }}>{error}</div>}
              <button className="btn-rust" type="submit" disabled={busy || !pw || !pw2} style={{ width: "100%", padding: "11px 0" }}>
                {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <KeyRound size={16} />} Simpan password
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
