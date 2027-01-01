"use client";
// =============================================================================
// PhoneClockCard — "Absen lewat HP" on the Lokasi page (G25-0, 29 Nov 2026).
// HP dan mesin finger (default, as before): workers tap Masuk / Pulang on the phone with GPS + selfie.
// Mesin finger saja (DKCB): the phone app has no Masuk / Pulang; it is for cuti, izin and (G25) perintah lembur.
// Saved with "Simpan" like the main machine's location; the change is audited.
// =============================================================================
import { AttendanceSettingsView, hrApi, readErrors } from "@/lib/api/hr";
import { Loader2, Save, Smartphone } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

const CHOICES: { value: boolean; title: string; text: string }[] = [
  { value: false, title: "Mesin finger saja",
    text: "Masuk dan pulang hanya dari mesin finger. HP karyawan dipakai untuk cuti dan izin (nanti juga perintah lembur), tanpa tombol Masuk / Pulang." },
  { value: true, title: "HP dan mesin finger",
    text: "Karyawan juga bisa absen Masuk dan Pulang di HP, dengan lokasi GPS dan selfie." },
];

export default function PhoneClockCard() {
  const [cfg, setCfg] = useState<AttendanceSettingsView | null>(null);
  const [choice, setChoice] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    hrApi.attendanceSettings()
      .then((s) => { setCfg(s); setChoice(s.phone_clock); })
      .catch((err) => setMsg({ ok: false, text: readErrors(err).summary }));
  }, []);

  const save = async () => {
    if (choice === null) return;
    setBusy(true); setMsg(null);
    try {
      const s = await hrApi.saveAttendanceSettings({ phone_clock: choice });
      setCfg(s); setChoice(s.phone_clock);
      setMsg({ ok: true, text: s.phone_clock ? "Tersimpan: karyawan bisa absen di HP dan mesin finger."
                                             : "Tersimpan: absen hanya dari mesin finger." });
    } catch (err) {
      setMsg({ ok: false, text: readErrors(err).summary });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card" style={{ padding: 18, marginTop: 18 }}>
      <div style={{ fontWeight: 800, fontSize: 17, color: "var(--midnight)", display: "flex", alignItems: "center", gap: 8 }}>
        <Smartphone size={18} /> Absen lewat HP
      </div>
      {!cfg ? (
        <div style={{ color: msg ? "var(--danger)" : "var(--steel)", marginTop: 8, fontSize: 13.5 }}>
          {msg ? msg.text : <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} />}
        </div>
      ) : (
        <>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 10, marginTop: 10 }}>
            {CHOICES.map((c) => (
              <label key={String(c.value)} style={{ display: "flex", gap: 10, padding: "10px 12px", borderRadius: 10, cursor: "pointer",
                                                     border: `1.5px solid ${choice === c.value ? "var(--midnight)" : "var(--line)"}`,
                                                     background: choice === c.value ? "var(--paper)" : "transparent" }}>
                <input type="radio" name="phone_clock" style={{ alignSelf: "flex-start", flexShrink: 0, marginTop: 3 }} checked={choice === c.value} onChange={() => { setChoice(c.value); setMsg(null); }} />
                <span>
                  <span style={{ fontWeight: 700, fontSize: 14 }}>{c.title}</span>
                  <span style={{ display: "block", fontSize: 12.5, color: "var(--steel)", marginTop: 2 }}>{c.text}</span>
                </span>
              </label>
            ))}
          </div>
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", marginTop: 10 }}>
            {choice !== cfg.phone_clock && (
              <button className="btn-rust" disabled={busy} onClick={save} style={{ padding: "6px 14px", fontSize: 13.5, display: "flex", alignItems: "center", gap: 6 }}>
                {busy ? <Loader2 size={14} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={14} />} Simpan
              </button>
            )}
            <span style={{ fontSize: 13, color: "var(--steel)" }}>
              {cfg.phone_logins} dari {cfg.employees} karyawan aktif sudah bisa login di HP.{" "}
              <Link href="/dashboard/karyawan" style={{ fontWeight: 700 }}>Aktifkan di menu Karyawan</Link>
            </span>
          </div>
          {msg && <div style={{ marginTop: 8, fontSize: 13.5, color: msg.ok ? "#2E7D4F" : "var(--danger)" }}>{msg.text}</div>}
        </>
      )}
    </div>
  );
}
