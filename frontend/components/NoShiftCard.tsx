"use client";
// =============================================================================
// NoShiftCard — "Karyawan tanpa shift" on the Shift page (G53, 1 Jan 2027).
// A machine file, somebody without a shift: an evening tap, then a tap the next morning. One working day (night work,
// "join", what SeeGaji always did) or two days that each miss a tap ("split")? The company answers once. Used by the
// next import only; people with a shift and saved attendance never change. Audited.
// =============================================================================
import { AttendanceSettingsView, hrApi, readErrors } from "@/lib/api/hr";
import { Loader2, Moon, Save } from "lucide-react";
import { useEffect, useState } from "react";

type Choice = AttendanceSettingsView["no_shift_overnight"];
const CHOICES: { value: Choice; title: string; text: string }[] = [
  { value: "join", title: "Gabungkan jadi satu hari kerja",
    text: "Untuk yang memang kerja malam. Contoh: tap 19.00, lalu tap 07.00 besoknya = masuk dan pulang." },
  { value: "split", title: "Pisahkan jadi dua hari",
    text: "Untuk yang kerja siang. Contoh: tap 15.00, lalu tap 06.30 besoknya = dua hari, masing-masing ada tap yang terlupa. HR yang memutuskan." },
];

export default function NoShiftCard() {
  const [cfg, setCfg] = useState<AttendanceSettingsView | null>(null);
  const [choice, setChoice] = useState<Choice | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    hrApi.attendanceSettings()
      .then((s) => { setCfg(s); setChoice(s.no_shift_overnight); })
      .catch((err) => setMsg({ ok: false, text: readErrors(err).summary }));
  }, []);

  const save = async () => {
    if (!choice) return;
    setBusy(true); setMsg(null);
    try {
      const s = await hrApi.saveAttendanceSettings({ no_shift_overnight: choice });
      setCfg(s); setChoice(s.no_shift_overnight);
      setMsg({ ok: true, text: "Tersimpan. Berlaku untuk file mesin yang diimport setelah ini." });
    } catch (err) {
      setMsg({ ok: false, text: readErrors(err).summary });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card" style={{ padding: 18, marginTop: 18 }}>
      <div style={{ fontWeight: 800, fontSize: 17, color: "var(--midnight)", display: "flex", alignItems: "center", gap: 8 }}>
        <Moon size={18} /> Karyawan tanpa shift
      </div>
      {!cfg ? (
        <div style={{ color: msg ? "var(--danger)" : "var(--steel)", marginTop: 8, fontSize: 13.5 }}>
          {msg ? msg.text : <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} />}
        </div>
      ) : (
        <>
          <div style={{ fontSize: 14, marginTop: 4 }}>
            Di file mesin finger ada tap sore atau malam, lalu tap pagi besoknya. Satu hari kerja atau dua?
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 10, marginTop: 10 }}>
            {CHOICES.map((c) => (
              <label key={c.value} style={{ display: "flex", gap: 10, padding: "10px 12px", borderRadius: 10, cursor: "pointer",
                                            border: `1.5px solid ${choice === c.value ? "var(--midnight)" : "var(--line)"}`,
                                            background: choice === c.value ? "var(--paper)" : "transparent" }}>
                <input type="radio" name="no_shift_overnight" style={{ alignSelf: "flex-start", flexShrink: 0, marginTop: 3 }} checked={choice === c.value} onChange={() => { setChoice(c.value); setMsg(null); }} />
                <span>
                  <span style={{ fontWeight: 700, fontSize: 14 }}>{c.title}</span>
                  <span style={{ display: "block", fontSize: 12.5, color: "var(--steel)", marginTop: 2 }}>{c.text}</span>
                </span>
              </label>
            ))}
          </div>
          <div style={{ fontSize: 13, color: "var(--steel)", marginTop: 10 }}>
            {cfg.without_shift} dari {cfg.employees} karyawan aktif belum punya shift. Yang punya shift tidak terpengaruh, dan absensi yang
            sudah tersimpan tidak berubah. Tap sebelum jam 05.00 (lembur lewat tengah malam) tetap digabung ke hari sebelumnya.
          </div>
          {choice !== cfg.no_shift_overnight && (
            <button className="btn-rust" disabled={busy} onClick={save}
                    style={{ padding: "6px 14px", fontSize: 13.5, display: "flex", alignItems: "center", gap: 6, marginTop: 10 }}>
              {busy ? <Loader2 size={14} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={14} />} Simpan
            </button>
          )}
          {msg && <div style={{ marginTop: 8, fontSize: 13.5, color: msg.ok ? "#2E7D4F" : "var(--danger)" }}>{msg.text}</div>}
        </>
      )}
    </div>
  );
}
