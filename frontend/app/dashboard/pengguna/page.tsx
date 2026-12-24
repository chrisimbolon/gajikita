"use client";
// =============================================================================
// /dashboard/pengguna — the company's office users (G22-1, 28 Nov 2026). Owner or admin only.
// Add an HR user (SeeGaji gives a temporary password, shown once, changed at first login), switch someone off,
// reset a forgotten password, change a role. Every change is in the audit log.
// G37-1 (21 Des 2026), Pengguna v2: "Undang pengguna" sends an e-mail with a one-time link (the person chooses their
// own password; a temporary password stays as the fallback for someone without e-mail); an invitation can be sent
// again or cancelled; "Ubah" edits name and No. HP; the owner can hand the company to an active admin ("Serahkan
// pemilik"), confirming with their own password, and becomes admin.
// G37-2 (21 Des 2026): "Ganti email". Someone with a password gets a one-time link at the NEW address; the e-mail
// changes when it is pressed ("Email baru belum dikonfirmasi" until then, can be cancelled). Someone still invited
// gets the address corrected at once and a fresh invitation (the old one stops working).
// G38-1 (22 Des 2026): the role "Staf HR (tanpa uang)", always tied to that person's own employee record ("Data
// karyawan orang ini"), so whatever is about themselves is decided by HR. Choosing the role on a row asks for it.
// =============================================================================
import { readErrors } from "@/lib/api/hr";
import { InviteSent, Member, MemberAction, MemberList, MemberRole, ROLE_LABELS, usersApi } from "@/lib/api/users";
import { ArrowLeft, Copy, KeyRound, Loader2, Mail, Pencil, Power, ShieldCheck, UserPlus } from "lucide-react";
import HelpLink from "@/components/guide/HelpLink";                                    // G30-3
import Link from "next/link";                                                                   // G30-1
import { useEffect, useState } from "react";

const DATE = new Intl.DateTimeFormat("id-ID", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

function TempPassword({ who, password, onClose }: { who: string; password: string; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="card" style={{ marginBottom: 14, background: "#FFF4E5", borderColor: "#F0C987" }}>
      <div style={{ fontWeight: 800, color: "#5C3D00", marginBottom: 6 }}>Password sementara untuk {who}</div>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <span className="mono" style={{ fontSize: 22, fontWeight: 700, letterSpacing: "0.06em", color: "var(--midnight)" }}>{password}</span>
        <button className="btn-ghost" onClick={() => { navigator.clipboard?.writeText(password); setCopied(true); }}
                style={{ padding: "5px 10px", fontSize: 12.5 }}>
          <Copy size={13} /> {copied ? "Tersalin" : "Salin"}
        </button>
      </div>
      <div style={{ fontSize: 13, color: "#5C3D00", marginTop: 8 }}>
        Hanya ditampilkan sekali. Sampaikan langsung atau lewat telepon, sebaiknya jangan lewat chat. Saat login pertama,
        {" "}{who} wajib membuat password sendiri.
      </div>
      <button className="btn-ghost" onClick={onClose} style={{ marginTop: 10, padding: "5px 10px", fontSize: 12.5 }}>
        Sudah saya catat
      </button>
    </div>
  );
}

function Sent({ who, sent, onClose }: { who: string; sent: InviteSent; onClose: () => void }) {      // G37-1
  return (
    <div className="card" style={{ marginBottom: 14, background: "var(--workshop-lt)", borderColor: "#BFE3CE" }}>
      <div style={{ fontWeight: 800, color: "var(--workshop)", marginBottom: 4 }}>Undangan untuk {who} terkirim ke {sent.email}</div>
      <div style={{ fontSize: 13.5 }}>
        Tautannya berlaku sampai {DATE.format(new Date(sent.expires_at))} dan hanya sekali pakai. {who} membuat password sendiri,
        lalu login dengan emailnya. Tidak masuk? Minta ia memeriksa folder spam, lalu pakai <b>Kirim ulang</b>.
      </div>
      <button className="btn-ghost" onClick={onClose} style={{ marginTop: 10, padding: "5px 10px", fontSize: 12.5 }}>Tutup</button>
    </div>
  );
}

const small: React.CSSProperties = { padding: "5px 9px", fontSize: 12.5 };

/** G38-1: why a Staf HR needs their own employee record. */
function StaffNote() {
  return (
    <div style={{ background: "var(--paper)", borderRadius: 10, padding: "10px 12px", fontSize: 13, margin: "10px 0 0", maxWidth: 620 }}>
      Dengan data ini, SeeGaji tahu mana absensi dan pengajuan miliknya sendiri. <b>Staf HR tidak bisa memutuskan absensi,
      lembur, izin, atau cuti untuk dirinya sendiri</b>, dan tidak melihat gaji, upah, rekening, BPJS, pajak, kasbon maupun payroll.
    </div>
  );
}

export default function UsersPage() {
  const [data, setData] = useState<MemberList | null>(null);
  const [denied, setDenied] = useState("");
  const [form, setForm] = useState<{ email: string; full_name: string; phone: string; role: MemberRole; employee: string }>(
    { email: "", full_name: "", phone: "", role: "hr", employee: "" });
  const [linking, setLinking] = useState<{ id: string; employee: string; makeStaff: boolean } | null>(null);   // G38-1
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [shown, setShown] = useState<{ who: string; password: string } | null>(null);
  const [sent, setSent] = useState<{ who: string; sent: InviteSent } | null>(null);                    // G37-1
  const [editing, setEditing] = useState<{ id: string; full_name: string; phone: string } | null>(null);
  const [handover, setHandover] = useState<{ id: string; password: string } | null>(null);
  const [emailing, setEmailing] = useState<{ id: string; email: string } | null>(null);              // G37-2
  const [pending, setPending] = useState<{ who: string; to: string; until: string } | null>(null);

  const load = () => usersApi.list().then(setData).catch((err) => setDenied(readErrors(err).summary || "Tidak bisa dibuka."));
  useEffect(() => { load(); }, []);

  const add = async (e: React.FormEvent | null, invite = true) => {                       // G37-1: invite by default
    e?.preventDefault();
    if (!invite && !window.confirm("Buat password sementara? Password itu tampil sekali di layar ini dan harus Anda "
                                   + "berikan langsung. Kalau orangnya punya email, lebih aman pakai Kirim undangan.")) return;
    setBusy("add");
    setError("");
    setShown(null);
    setSent(null);
    try {
      const res = await usersApi.add({ ...form, email: form.email.trim(), full_name: form.full_name.trim(), invite,
                                       employee: form.role === "staff" ? form.employee : undefined });
      if (res.temp_password) setShown({ who: res.member.user.full_name, password: res.temp_password });
      if (res.invite) setSent({ who: res.member.user.full_name, sent: res.invite });
      setForm({ email: "", full_name: "", phone: "", role: "hr", employee: "" });
      await load();
    } catch (err) {
      setError(readErrors(err).summary || "Gagal menambah pengguna.");
    } finally {
      setBusy(null);
    }
  };

  const act = async (m: Member, action: MemberAction, role?: MemberRole, extra?: Record<string, string>) => {
    const invited = !!m.invite;
    const ask = { deactivate: invited ? `Batalkan undangan untuk ${m.user.full_name}? Tautannya langsung tidak berlaku.`
                                      : `Nonaktifkan ${m.user.full_name}? Ia langsung keluar dari semua perangkat dan tidak bisa login.`,
                  reset_password: `Reset password ${m.user.full_name}? Password lamanya langsung tidak berlaku.`,
                  make_owner: `Serahkan pemilik perusahaan kepada ${m.user.full_name}? Anda menjadi Admin, dan hanya `
                              + `${m.user.full_name} yang bisa mengembalikannya.`,
                  cancel_email: `Batalkan ganti email ${m.user.full_name}? Tautan konfirmasinya langsung tidak berlaku.`,
                  activate: "", set_role: "", resend_invite: "", edit: "", change_email: "",
                  set_employee: "", set_access_role: "" }[action];                         // G38-1b, G39-1: no question
    if (ask && !window.confirm(ask)) return;
    setBusy(m.id + action);
    setError("");
    setShown(null);
    setSent(null);
    setPending(null);
    try {
      const res = await usersApi.act(m.id, action, role, extra);
      if (res.email_change) setPending({ who: m.user.full_name, to: res.email_change.new_email, until: res.email_change.expires_at });
      if (action === "change_email") setEmailing(null);
      if (action === "set_employee" || (action === "set_role" && role === "staff")) setLinking(null);   // G38-1
      if (res.temp_password) setShown({ who: m.user.full_name, password: res.temp_password });
      if (res.invite) setSent({ who: m.user.full_name, sent: res.invite });
      if (action === "edit") setEditing(null);
      if (action === "make_owner") setHandover(null);
      await load();
    } catch (err) {
      setError(readErrors(err).summary || "Gagal menyimpan.");
    } finally {
      setBusy(null);
    }
  };

  if (denied) return <div className="card">{denied}</div>;
  if (!data) return <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} />;
  const canTouch = (m: Member) => !m.is_me && data.can_assign.includes(m.role);
  const options = data.employee_options ?? [];                                              // G38-1
  const heirs = data.my_role === "owner"                                                   // G37-1: who may become owner
    ? data.members.filter((m) => m.role === "admin" && m.is_active && !m.invite) : [];

  return (
    <div>
      <Link href="/dashboard/pengaturan" style={{ fontSize: 13.5, display: "inline-flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
        <ArrowLeft size={14} /> Pengaturan
      </Link>{/* G30-1 */}
      <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>Pengguna<HelpLink to="pengguna" /></h1>
      <div style={{ color: "var(--steel)", marginBottom: 18 }}>
        Siapa saja yang boleh membuka SeeGaji di kantor. Setiap orang punya login sendiri, jadi riwayat perubahan
        menunjukkan siapa melakukan apa.
      </div>

      {shown && <TempPassword who={shown.who} password={shown.password} onClose={() => setShown(null)} />}
      {sent && <Sent who={sent.who} sent={sent.sent} onClose={() => setSent(null)} />}
      {pending && (                                                                         /* G37-2 */
        <div className="card" style={{ marginBottom: 14, background: "var(--workshop-lt)", borderColor: "#BFE3CE" }}>
          <div style={{ fontWeight: 800, color: "var(--workshop)", marginBottom: 4 }}>Tautan konfirmasi terkirim ke {pending.to}</div>
          <div style={{ fontSize: 13.5 }}>
            Email login {pending.who} berganti setelah tautan itu ditekan (berlaku sampai {DATE.format(new Date(pending.until))}).
            Sampai saat itu, {pending.who} tetap login dengan email lama.
          </div>
          <button className="btn-ghost" onClick={() => setPending(null)} style={{ marginTop: 10, padding: "5px 10px", fontSize: 12.5 }}>Tutup</button>
        </div>
      )}
      {error && <div className="card" style={{ marginBottom: 14, color: "var(--danger)" }}>{error}</div>}

      <form className="card" onSubmit={add} style={{ marginBottom: 14 }}>
        <div style={{ fontSize: 16, fontWeight: 800, color: "var(--midnight)", display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
          <UserPlus size={17} /> Undang pengguna
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10 }}>
          <label><div className="label">Nama</div>
            <input className="input" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} style={{ width: "100%" }} /></label>
          <label><div className="label">Email (untuk login)</div>
            <input className="input" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} style={{ width: "100%" }} /></label>
          <label><div className="label">No. HP (boleh kosong)</div>
            <input className="input" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} style={{ width: "100%" }} /></label>
          <label><div className="label">Peran</div>
            <select className="input" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as MemberRole })} style={{ width: "100%" }}>
              {data.can_assign.map((r) => <option key={r} value={r}>{r === "staff" ? "Staf HR (tanpa uang)" : ROLE_LABELS[r]}</option>)}
            </select></label>
          {form.role === "staff" && (                                                         /* G38-1 */
            <label><div className="label">Data karyawan orang ini</div>
              <select className="input" value={form.employee} style={{ width: "100%" }}
                      onChange={(e) => { const o = options.find((x) => x.id === e.target.value);
                                         setForm({ ...form, employee: e.target.value, full_name: form.full_name || o?.full_name || "" }); }}>
                <option value="">Pilih…</option>
                {options.map((o) => <option key={o.id} value={o.id}>{o.full_name} ({o.employee_no})</option>)}
              </select></label>
          )}
        </div>
        {form.role === "staff" && <StaffNote />}
        <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "8px 0 10px" }}>
          HR: semua halaman kantor. Admin: sama dengan HR, ditambah mengatur pengguna HR. Staf HR: absensi, Perlu Tinjau,
          lembur (jam), cuti dan data karyawan, tanpa gaji dan rupiah. Orangnya menerima email dan membuat password sendiri; tidak ada password yang
          dilihat orang lain.
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
          <button className="btn-rust" disabled={busy === "add" || !form.email || !form.full_name || (form.role === "staff" && !form.employee)}>
            {busy === "add" ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Mail size={15} />} Kirim undangan
          </button>
          <button type="button" className="btn-ghost" disabled={busy === "add" || !form.email || !form.full_name || (form.role === "staff" && !form.employee)}
                  onClick={() => add(null, false)} style={{ fontSize: 13 }}>
            Tidak punya email? Buat password sementara
          </button>
        </div>
      </form>

      {linking && (() => {                                                                   /* G38-1 */
        const m = data.members.find((x) => x.id === linking.id);
        if (!m) return null;
        const choices = m.employee && !options.some((o) => o.id === m.employee!.id) ? [m.employee, ...options] : options;
        return (
          <form className="card" style={{ marginBottom: 14 }}
                onSubmit={(e) => { e.preventDefault();
                                   if (linking.makeStaff) act(m, "set_role", "staff", { employee: linking.employee });
                                   else act(m, "set_employee", undefined, { employee: linking.employee }); }}>
            <div style={{ fontWeight: 800, color: "var(--midnight)", marginBottom: 4 }}>
              {linking.makeStaff ? `Jadikan ${m.user.full_name} Staf HR` : `Data karyawan ${m.user.full_name}`}</div>
            <label style={{ display: "block", maxWidth: 360 }}><div className="label">Data karyawan orang ini</div>
              <select className="input" value={linking.employee} onChange={(e) => setLinking({ ...linking, employee: e.target.value })}
                      style={{ width: "100%" }}>
                <option value="">Pilih…</option>
                {choices.map((o) => <option key={o.id} value={o.id}>{o.full_name} ({o.employee_no})</option>)}
              </select></label>
            <StaffNote />
            <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
              <button className="btn-rust" disabled={!!busy || !linking.employee}>Simpan</button>
              <button type="button" className="btn-ghost" onClick={() => setLinking(null)}>Batal</button>
            </div>
          </form>
        );
      })()}

      {editing && (                                                                          /* G37-1: Ubah */
        <form className="card" style={{ marginBottom: 14 }}
              onSubmit={(e) => { e.preventDefault(); const m = data.members.find((x) => x.id === editing.id);
                                 if (m) act(m, "edit", undefined, { full_name: editing.full_name, phone: editing.phone }); }}>
          <div style={{ fontWeight: 800, color: "var(--midnight)", marginBottom: 10 }}>Ubah pengguna</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10 }}>
            <label><div className="label">Nama</div>
              <input className="input" value={editing.full_name} onChange={(e) => setEditing({ ...editing, full_name: e.target.value })} style={{ width: "100%" }} /></label>
            <label><div className="label">No. HP (boleh kosong)</div>
              <input className="input" value={editing.phone} onChange={(e) => setEditing({ ...editing, phone: e.target.value })} style={{ width: "100%" }} /></label>
          </div>
          <div style={{ fontSize: 12.5, color: "var(--steel)", margin: "8px 0 10px" }}>
            Email login diganti lewat{" "}
            <button type="button" className="btn-ghost" style={{ ...small, display: "inline-flex" }}
                    onClick={() => { const m = data.members.find((x) => x.id === editing.id);
                                     setEditing(null); if (m) setEmailing({ id: m.id, email: "" }); }}>
              <Mail size={13} /> Ganti email</button>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn-rust" disabled={!!busy || !editing.full_name.trim()}>Simpan</button>
            <button type="button" className="btn-ghost" onClick={() => setEditing(null)}>Batal</button>
          </div>
        </form>
      )}

      {emailing && (() => {                                                                  /* G37-2: Ganti email */
        const m = data.members.find((x) => x.id === emailing.id);
        if (!m) return null;
        const invited = !!m.invite;
        return (
          <form className="card" style={{ marginBottom: 14 }}
                onSubmit={(e) => { e.preventDefault(); act(m, "change_email", undefined, { email: emailing.email.trim() }); }}>
            <div style={{ fontWeight: 800, color: "var(--midnight)", marginBottom: 4 }}>Ganti email login {m.user.full_name}</div>
            <div style={{ fontSize: 13.5, color: "var(--steel)", marginBottom: 10 }}>
              Sekarang: <b style={{ color: "var(--ink)" }}>{m.user.email}</b>.{" "}
              {invited
                ? "Undangan baru dikirim ke email baru; undangan lama langsung tidak berlaku."
                : `Tautan konfirmasi dikirim ke email baru. Email berganti setelah ${m.user.full_name} menekan tautan itu; sampai saat itu login tetap dengan email lama.`}
            </div>
            <label style={{ display: "block", maxWidth: 360 }}><div className="label">Email baru</div>
              <input className="input" type="email" value={emailing.email} autoFocus
                     onChange={(e) => setEmailing({ ...emailing, email: e.target.value })} style={{ width: "100%" }} /></label>
            <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
              <button className="btn-rust" disabled={!!busy || !emailing.email.trim()}>
                <Mail size={15} /> {invited ? "Kirim undangan baru" : "Kirim tautan konfirmasi"}</button>
              <button type="button" className="btn-ghost" onClick={() => setEmailing(null)}>Batal</button>
            </div>
          </form>
        );
      })()}

      {handover && (                                                                         /* G37-1: Serahkan pemilik */
        <form className="card" style={{ marginBottom: 14 }}
              onSubmit={(e) => { e.preventDefault(); const m = data.members.find((x) => x.id === handover.id);
                                 if (m) act(m, "make_owner", undefined, { password: handover.password }); }}>
          <div style={{ fontWeight: 800, color: "var(--midnight)", marginBottom: 4 }}>Serahkan pemilik</div>
          <div style={{ fontSize: 13.5, color: "var(--steel)", marginBottom: 10 }}>
            Pemilik baru harus Admin yang aktif. Setelah diserahkan, Anda menjadi Admin; hanya pemilik baru yang bisa mengembalikannya.</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 10 }}>
            <label><div className="label">Pemilik baru</div>
              <select className="input" value={handover.id} onChange={(e) => setHandover({ ...handover, id: e.target.value })} style={{ width: "100%" }}>
                {heirs.map((m) => <option key={m.id} value={m.id}>{m.user.full_name} (Admin)</option>)}
              </select></label>
            <label><div className="label">Password Anda</div>
              <input className="input" type="password" autoComplete="current-password" value={handover.password}
                     onChange={(e) => setHandover({ ...handover, password: e.target.value })} style={{ width: "100%" }} /></label>
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <button className="btn-rust" disabled={!!busy || !handover.password}><ShieldCheck size={15} /> Serahkan</button>
            <button type="button" className="btn-ghost" onClick={() => setHandover(null)}>Batal</button>
          </div>
        </form>
      )}

      <div className="card" style={{ padding: 0, overflowX: "auto" }}>
        <table className="data-table" style={{ width: "100%" }}>
          <thead><tr><th>Nama</th><th>Peran</th><th>Status</th><th>Login terakhir</th><th /></tr></thead>
          <tbody>
            {data.members.map((m) => (
              <tr key={m.id} style={{ opacity: m.is_active ? 1 : 0.55 }}>
                <td>
                  <div style={{ fontWeight: 700 }}>{m.user.full_name}{m.is_me ? " (saya)" : ""}</div>
                  <div style={{ fontSize: 12.5, color: "var(--steel)" }}>{m.user.email}</div>
                  {m.role === "staff" && (                                                          /* G38-1 */
                    <div style={{ fontSize: 12.5, marginTop: 3 }}>
                      {m.employee
                        ? <>Data karyawan: <b>{m.employee.full_name}</b> ({m.employee.employee_no})</>
                        : <span style={{ color: "var(--danger)", fontWeight: 700 }}>Belum terhubung ke data karyawan: belum bisa membuka apa pun</span>}
                      {canTouch(m) && (
                        <button className="btn-ghost" disabled={!!busy} style={{ padding: "2px 7px", fontSize: 12, marginLeft: 6 }}
                                onClick={() => setLinking({ id: m.id, employee: m.employee?.id ?? "", makeStaff: false })}>
                          {m.employee ? "Ganti" : "Hubungkan"}</button>
                      )}
                      <div style={{ marginTop: 4, display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>   {/* G39-1 */}
                        <span>Peran akses:</span>
                        {canTouch(m) ? (
                          <select className="input" value={m.access_role?.key ?? "bawaan"} disabled={!!busy}
                                  aria-label={`Peran akses ${m.user.full_name}`} style={{ width: "auto", padding: "3px 6px", fontSize: 12.5 }}
                                  onChange={(e) => act(m, "set_access_role", undefined, { access_role: e.target.value })}>
                            {(data.access_roles ?? [{ key: "bawaan", name: "Staf HR (tanpa uang)" }]).map((r) =>
                              <option key={r.key} value={r.key}>{r.name}</option>)}
                          </select>
                        ) : <b>{m.access_role?.name ?? "Staf HR (tanpa uang)"}</b>}
                        <Link href="/dashboard/akses" style={{ fontSize: 12 }}>Atur peran →</Link>
                      </div>
                    </div>
                  )}
                  {m.email_change && (                                                              /* G37-2 */
                    <div style={{ fontSize: 12.5, marginTop: 3 }}>
                      <span style={{ color: "var(--steel)" }}>→ </span><b>{m.email_change.new_email}</b>{" "}
                      <span className="pill" style={{ background: "var(--hazard-light)", color: "var(--marigold-ink)", fontSize: 11.5 }}>
                        belum dikonfirmasi</span>
                      {canTouch(m) && (
                        <button className="btn-ghost" disabled={!!busy} onClick={() => act(m, "cancel_email")}
                                style={{ padding: "2px 7px", fontSize: 12, marginLeft: 6 }}>Batalkan</button>
                      )}
                    </div>
                  )}
                </td>
                <td>
                  {canTouch(m) && m.is_active && data.can_assign.length > 1 ? (
                    <select className="input" value={m.role} disabled={!!busy}
                            onChange={(e) => { const r = e.target.value as MemberRole;                 /* G38-1 */
                                               if (r === "staff" && !m.employee) setLinking({ id: m.id, employee: "", makeStaff: true });
                                               else act(m, "set_role", r); }}
                            style={{ padding: "4px 28px 4px 8px", width: "auto", minWidth: 120 }}>{/* G38-2: "Staf HR" fits */}
                      {data.can_assign.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
                    </select>
                  ) : m.role_label}
                </td>
                <td>
                  {!m.is_active ? <span className="pill">Nonaktif</span>
                    : m.invite ? (m.invite.open                                                /* G37-1 */
                      ? <><span className="pill" style={{ background: "var(--hazard-light)", color: "var(--marigold-ink)" }}>Undangan terkirim</span>
                          <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 3 }}>sampai {DATE.format(new Date(m.invite.expires_at!))}</div></>
                      : <span className="pill" style={{ background: "var(--danger-light)", color: "var(--danger)" }}>Undangan habis</span>)
                    : m.user.must_change_password ? <span className="pill" style={{ background: "#FFF4E5", color: "#8A5A00" }}>Belum ganti password</span>
                    : <span className="pill" style={{ background: "#E7F4EC", color: "#1F7A4D" }}>Aktif</span>}
                </td>
                <td style={{ fontSize: 13, color: "var(--steel)" }}>{m.user.last_login ? DATE.format(new Date(m.user.last_login)) : "Belum pernah"}</td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                  {m.is_me && heirs.length > 0 && !handover && (                                      /* G37-1 */
                    <button className="btn-ghost" disabled={!!busy} onClick={() => setHandover({ id: heirs[0].id, password: "" })}
                            style={small}><ShieldCheck size={13} /> Serahkan pemilik</button>
                  )}
                  {canTouch(m) && m.is_active && m.invite && (                                       /* G37-1 */
                    <>
                      <button className="btn-ghost" disabled={!!busy} onClick={() => act(m, "resend_invite")}
                              style={{ ...small, marginRight: 6 }}><Mail size={13} /> Kirim ulang</button>
                      <button className="btn-ghost" disabled={!!busy} onClick={() => setEmailing({ id: m.id, email: "" })}
                              style={{ ...small, marginRight: 6 }}><Pencil size={13} /> Ganti email</button>
                      <button className="btn-ghost" disabled={!!busy} onClick={() => act(m, "deactivate")}
                              style={{ ...small, color: "var(--danger)" }}>Batalkan</button>
                    </>
                  )}
                  {canTouch(m) && !(m.is_active && m.invite) && (m.is_active ? (
                    <>
                      <button className="btn-ghost" disabled={!!busy}
                              onClick={() => setEditing({ id: m.id, full_name: m.user.full_name, phone: m.user.phone || "" })}
                              style={{ ...small, marginRight: 6 }}><Pencil size={13} /> Ubah</button>
                      <button className="btn-ghost" disabled={!!busy} onClick={() => act(m, "reset_password")}
                              style={{ padding: "5px 9px", fontSize: 12.5, marginRight: 6 }}><KeyRound size={13} /> Reset password</button>
                      <button className="btn-ghost" disabled={!!busy} onClick={() => act(m, "deactivate")}
                              style={{ padding: "5px 9px", fontSize: 12.5, color: "var(--danger)" }}><Power size={13} /> Nonaktifkan</button>
                    </>
                  ) : (
                    <button className="btn-ghost" disabled={!!busy} onClick={() => act(m, "activate")}
                            style={{ padding: "5px 9px", fontSize: 12.5 }}><Power size={13} /> Aktifkan lagi</button>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
