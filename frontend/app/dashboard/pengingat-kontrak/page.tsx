"use client";
// =============================================================================
// /dashboard/pengingat-kontrak — Pengaturan → Pengingat kontrak (G43-3b, 26 Des 2026; backend G43-3a).
// Off until the company switches it on. On: the Ringkasan card «Kontrak & masa percobaan · perlu diputuskan», the
// HR phone home «kontrak habis», and the e-mails (weekly summary + «tinggal N hari / sudah lewat»), sent by the
// server every 15 minutes, each reminder once. HR only (the server checks too). Every change is in the audit log.
// =============================================================================
import HelpLink from "@/components/guide/HelpLink";
import { useStaffView } from "@/components/StaffReadOnly";
import { contractsApi, type ReminderRules, type ReminderSettings } from "@/lib/api/contracts";
import { readErrors } from "@/lib/api/hr";
import { ArrowLeft, Loader2, Save } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

const hint: React.CSSProperties = { fontSize: 12.5, color: "var(--steel)", marginTop: 4, lineHeight: 1.5 };
const row: React.CSSProperties = { display: "flex", alignItems: "center", gap: 8, fontSize: 14, flexWrap: "wrap" };

export default function ContractReminderPage() {
  const staff = useStaffView();
  const [data, setData] = useState<ReminderSettings | null>(null);
  const [form, setForm] = useState<ReminderRules | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (staff) return;
    contractsApi.settings().then((d) => { setData(d); setForm(d.rules); })
      .catch((e) => setMessage({ ok: false, text: readErrors(e).summary }));
  }, [staff]);

  if (staff) return <div className="card">Pengingat kontrak diatur oleh HR.</div>;
  if (!form || !data) {
    return message ? <div className="card" style={{ color: "var(--danger)" }}>{message.text}</div>
      : <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} />;
  }

  const set = <K extends keyof ReminderRules>(k: K, v: ReminderRules[K]) => { setForm({ ...form, [k]: v }); setMessage(null); };
  const changed = JSON.stringify(form) !== JSON.stringify(data.rules);
  const save = async () => {
    setBusy(true); setMessage(null);
    try {
      const d = await contractsApi.saveSettings(form);
      setData(d); setForm(d.rules);
      setMessage({ ok: true, text: d.rules.enabled ? "Tersimpan. Pengingat kontrak menyala." : "Tersimpan. Pengingat kontrak mati." });
    } catch (e) {
      setMessage({ ok: false, text: readErrors(e).summary });
    } finally {
      setBusy(false);
    }
  };
  const num = (k: "contract_days" | "probation_days" | "urgent_days", max: number) => (
    <input className="input" inputMode="numeric" aria-label={k} value={String(form[k])} style={{ width: 70, textAlign: "center" }}
           onChange={(e) => set(k, Math.min(max, Number(e.target.value.replace(/\D/g, "") || 0)))} />
  );
  const tick = (k: "weekly" | "urgent" | "to_admins" | "to_staff", label: React.ReactNode) => (
    <label style={{ ...row, marginTop: 8 }}>
      <input type="checkbox" checked={form[k]} onChange={(e) => set(k, e.target.checked)} /> {label}
    </label>
  );
  const off = !form.enabled;

  return (
    <div style={{ maxWidth: 760 }}>
      <Link href="/dashboard/pengaturan" style={{ fontSize: 13.5, display: "inline-flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
        <ArrowLeft size={14} /> Pengaturan
      </Link>
      <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>
        Pengingat kontrak<HelpLink to="kontrak" />
      </h1>
      <div style={{ color: "var(--steel)", marginBottom: 18, lineHeight: 1.5 }}>
        SeeGaji mengingatkan kontrak (PKWT) yang segera habis dan masa percobaan yang segera selesai. <b>HR yang memutuskan</b>:
        tidak ada yang berubah sebelum HR memilih Perpanjang, Jadikan tetap atau Tidak diperpanjang.
      </div>

      {message && (
        <div role="status" style={{ background: message.ok ? "var(--workshop-lt)" : "var(--danger-light)", color: message.ok ? "var(--workshop)" : "var(--danger)",
                                    padding: "10px 14px", borderRadius: 8, fontWeight: 600, fontSize: 14, marginBottom: 14 }}>{message.text}</div>
      )}

      <section className="card" style={{ marginBottom: 14 }}>
        <label style={{ ...row, fontWeight: 800, fontSize: 15 }}>
          <input type="checkbox" checked={form.enabled} onChange={(e) => set("enabled", e.target.checked)} /> Ingatkan HR
        </label>
        <div style={hint}>Menyala: kartu «perlu diputuskan» di Ringkasan, «kontrak habis» di beranda HP HR, dan email di bawah.</div>

        <div style={{ opacity: off ? 0.55 : 1 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: 14, marginTop: 14 }}>
            <div><div className="label">Kontrak habis</div><div style={row}>{num("contract_days", 120)} hari sebelumnya</div></div>
            <div><div className="label">Masa percobaan selesai</div><div style={row}>{num("probation_days", 60)} hari sebelumnya</div></div>
          </div>
          <div style={hint}>Yang sudah lewat dan belum diputuskan tetap muncul (merah) sampai diputuskan.</div>

          <div className="label" style={{ marginTop: 16 }}>Email</div>
          {tick("weekly", <>Ringkasan tiap{" "}
            <select className="input" value={form.weekday} onChange={(e) => set("weekday", Number(e.target.value))} style={{ width: 120, display: "inline-block" }}>
              {data.days.map((d, i) => <option key={d} value={i}>{d}</option>)}
            </select>{" "}pukul{" "}
            <input className="input" type="time" value={form.at} onChange={(e) => set("at", e.target.value)} style={{ width: 110, display: "inline-block" }} />
            <span style={{ color: "var(--steel)" }}>(hanya kalau ada nama)</span></>)}
          {tick("urgent", <>Email lagi saat tinggal {num("urgent_days", 30)} hari atau sudah lewat <span style={{ color: "var(--steel)" }}>(sekali per orang)</span></>)}

          <div className="label" style={{ marginTop: 16 }}>Dikirim ke</div>
          {tick("to_admins", "Pemilik, Admin dan HR")}
          {tick("to_staff", "Peran staf yang membuka «Detail karyawan» (Lihat / Ubah)")}
          <div style={{ ...hint, marginTop: 8 }}>
            {data.recipients.length
              ? <>Sekarang: {data.recipients.map((r) => `${r.name} (${r.email})`).join(", ")}.</>
              : "Belum ada penerima dengan email."}
            {!data.email_ready && " Pengiriman email belum diatur di server: hubungi admin SeeGaji."}
          </div>
          <div style={hint}>Isi email: nama, jabatan dan tanggal saja; tanpa gaji, tanpa NIK. Staf hanya melihat daftarnya; keputusan tetap HR.</div>
        </div>
      </section>

      <button className="btn-rust" onClick={save} disabled={busy || !changed}>
        {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={15} />} Simpan
      </button>
    </div>
  );
}
