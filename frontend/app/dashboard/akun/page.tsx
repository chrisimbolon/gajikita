"use client";
// =============================================================================
// /dashboard/akun — "Akun saya" (G22-1, 28 Nov 2026): who I am, and "Ubah password".
// A temporary password (a new user, or one reset by the owner) is changed here first;
// the layout keeps every other page closed until then. Changing it signs out every other device.
// G37-2 (21 Des 2026): "Email login" — a new e-mail, confirmed with my password here and then a link sent to the
// NEW address; it changes only when that link is pressed (the old one works until then). Can be cancelled.
// =============================================================================
import { useAuth } from "@/context/AuthContext";
import { authApi } from "@/lib/api/auth";
import { MyEmail, myEmailApi } from "@/lib/api/emailChange";
import { CheckCircle2, KeyRound, Loader2, Mail, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";

const WHEN = new Intl.DateTimeFormat("id-ID", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function EmailCard() {                                                                     // G37-2
  const [mine, setMine] = useState<MyEmail | null>(null);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ email: "", password: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => { myEmailApi.get().then(setMine).catch(() => undefined); }, []);
  const run = async (f: () => Promise<MyEmail>, after?: () => void) => {
    setBusy(true); setErrors({});
    try { setMine(await f()); after?.(); }
    catch (err) {
      const e = err as { response?: { data?: { message?: string } } };
      setErrors(e?.response?.data?.message ? { _: e.response.data.message } : fieldErrors(err));
    }
    finally { setBusy(false); }
  };
  if (!mine) return null;
  const p = mine.pending;
  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <div style={{ fontSize: 16, fontWeight: 800, color: "var(--midnight)", display: "flex", alignItems: "center", gap: 8 }}>
        <Mail size={17} /> Email login
      </div>
      <div style={{ fontSize: 14, margin: "4px 0 10px" }}>{mine.email}</div>
      {p && (
        <div style={{ background: "var(--hazard-light)", border: "1px solid #F1D29A", borderRadius: 10, padding: "10px 12px",
                      fontSize: 13.5, color: "var(--hazard-dark)", marginBottom: 10 }}>
          <b>Menunggu konfirmasi:</b> {p.new_email}<br />
          Buka email di alamat itu dan tekan <b>Konfirmasi email baru</b> (berlaku sampai {WHEN.format(new Date(p.expires_at))}).
          Sampai saat itu, login tetap dengan {mine.email}.
          <div style={{ marginTop: 8 }}>
            <button className="btn-ghost" disabled={busy} onClick={() => run(() => myEmailApi.cancel())}
                    style={{ padding: "5px 10px", fontSize: 12.5 }}>Batalkan ganti email</button>
          </div>
        </div>
      )}
      {!open ? (
        <button className="btn-ghost" onClick={() => setOpen(true)} style={{ fontSize: 13.5 }}>
          {p ? "Ganti ke email lain" : "Ganti email login"}</button>
      ) : (
        <form onSubmit={(e) => { e.preventDefault();
                                 run(() => myEmailApi.request(form.email.trim(), form.password),
                                     () => { setOpen(false); setForm({ email: "", password: "" }); }); }}>
          <label style={{ display: "block", marginBottom: 10 }}>
            <div className="label">Email baru</div>
            <input className="input" type="email" autoComplete="email" value={form.email}
                   onChange={(e) => setForm({ ...form, email: e.target.value })} style={{ width: "100%" }} />
            {errors.new_email && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{errors.new_email}</div>}
          </label>
          <label style={{ display: "block", marginBottom: 10 }}>
            <div className="label">Password Anda</div>
            <input className="input" type="password" autoComplete="current-password" value={form.password}
                   onChange={(e) => setForm({ ...form, password: e.target.value })} style={{ width: "100%" }} />
            {errors.password && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{errors.password}</div>}
          </label>
          <div style={{ fontSize: 12.5, color: "var(--steel)", marginBottom: 10 }}>
            SeeGaji mengirim tautan ke email baru. Email login baru berganti setelah tautan itu ditekan; password tetap sama.
          </div>
          {errors._ && <div style={{ color: "var(--danger)", fontSize: 13, marginBottom: 10 }}>{errors._}</div>}
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn-rust" disabled={busy || !form.email.trim() || !form.password}>
              {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Mail size={15} />} Kirim tautan konfirmasi
            </button>
            <button type="button" className="btn-ghost" onClick={() => { setOpen(false); setErrors({}); }}>Batal</button>
          </div>
        </form>
      )}
    </div>
  );
}

function fieldErrors(err: unknown): Record<string, string> {
  const e = err as { response?: { data?: { errors?: Record<string, string[]>; detail?: string } } };
  if (!e?.response) return { _: "Tidak bisa terhubung ke server. Periksa koneksi lalu coba lagi." };
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(e.response.data?.errors ?? {})) out[k] = (Array.isArray(v) ? v : [String(v)]).join(" ");
  if (!Object.keys(out).length) out._ = e.response.data?.detail ?? "Gagal menyimpan. Coba lagi.";
  return out;
}

export default function AccountPage() {
  const { user, organization, orgRole, updateUser } = useAuth();
  const [form, setForm] = useState({ old: "", next: "", again: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(false);
  const mustChange = !!user?.must_change_password;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setDone(false);
    if (form.next !== form.again) { setErrors({ again: "Ketik password baru yang sama dua kali." }); return; }
    setSaving(true);
    setErrors({});
    try {
      updateUser(await authApi.changePassword(form.old, form.next));
      setForm({ old: "", next: "", again: "" });
      setDone(true);
    } catch (err) {
      setErrors(fieldErrors(err));
    } finally {
      setSaving(false);
    }
  };

  const input = (key: "old" | "next" | "again", label: string, error?: string) => (
    <label style={{ display: "block", marginBottom: 12 }}>
      <div className="label">{label}</div>
      <input className="input" type="password" autoComplete={key === "old" ? "current-password" : "new-password"}
             value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} style={{ width: "100%" }} />
      {error && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 4 }}>{error}</div>}
    </label>
  );

  return (
    <div style={{ maxWidth: 560 }}>
      <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Akun saya</h1>
      <div style={{ color: "var(--steel)", marginBottom: 18 }}>
        {user?.full_name} · {user?.email}{organization ? ` · ${organization.name}` : ""}
        {orgRole ? ` · ${orgRole === "owner" ? "Pemilik" : orgRole === "admin" ? "Admin" : "HR"}` : ""}
      </div>

      {mustChange && (
        <div className="card" style={{ marginBottom: 14, background: "#FFF4E5", borderColor: "#F0C987", display: "flex", gap: 10 }}>
          <ShieldAlert size={18} style={{ color: "#8A5A00", flexShrink: 0, marginTop: 2 }} />
          <div style={{ fontSize: 14, color: "#5C3D00" }}>
            <b>Ganti password sementara dulu.</b> Password ini diberikan orang lain, jadi buat password sendiri sebelum
            memakai SeeGaji. Password lama = password sementara yang Anda terima.
          </div>
        </div>
      )}

      {!mustChange && <EmailCard />}

      <form className="card" onSubmit={save}>
        <div style={{ fontSize: 16, fontWeight: 800, color: "var(--midnight)", display: "flex", alignItems: "center", gap: 8 }}>
          <KeyRound size={17} /> Ubah password
        </div>
        <div style={{ fontSize: 13, color: "var(--steel)", margin: "2px 0 14px" }}>
          Minimal 8 karakter, jangan sama dengan email atau nama. Setelah diganti, semua perangkat lain otomatis keluar.
        </div>
        {input("old", mustChange ? "Password sementara" : "Password lama", errors.old_password)}
        {input("next", "Password baru", errors.new_password)}
        {input("again", "Ulangi password baru", errors.again)}
        {errors._ && <div style={{ color: "var(--danger)", fontSize: 13, marginBottom: 10 }}>{errors._}</div>}
        {done && (
          <div style={{ color: "var(--success, #1F7A4D)", fontSize: 13.5, fontWeight: 600, marginBottom: 10, display: "flex", gap: 6 }}>
            <CheckCircle2 size={16} /> Password diganti. Perangkat lain sudah dikeluarkan.
          </div>
        )}
        <button className="btn-rust" disabled={saving || !form.old || !form.next || !form.again}
                style={{ width: "100%", justifyContent: "center" }}>
          {saving ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : "Simpan password baru"}
        </button>
      </form>
    </div>
  );
}
