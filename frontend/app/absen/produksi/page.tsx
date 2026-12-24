"use client";
// =============================================================================
// /absen/produksi — the operator's phone (G26-2, 3 Des 2026). Mirrors backend/apps/payroll/production.py.
// Only for the employees HR named as operator of a rate "Diisi lewat: Produksi" (Pengaturan payroll). Per jenis:
// enter date, person, quantity (No. DO / note optional); the last 40 days by date, with "Hapus" while the payroll
// of that date is open. Quantities only: no rupiah on this page.
// G36-4 (20 Des 2026): "Sudah dicatat" starts folded (the latest day in one line); unfolded, every day is one line
// with its total and number of people, the newest one open.
// G43-1b (24 Des 2026): a rate that asks the vehicle / machine (Hari Fuso: Fuso BP 8850 BU) is entered one by one,
// with the vehicle; «Isi per hari» is not offered for it.
// =============================================================================
import ProductionDayGrid from "@/components/ProductionDayGrid";                            // G26-3
import ProductionEntryForm from "@/components/ProductionEntryForm";
import { periodText } from "@/lib/api/leave";
import { DayBody, EntryBody, OperatorHome, ProdEntry, productionApi, qtyText } from "@/lib/api/production";
import { errorMessage } from "@/lib/api/worker";
import { tokenStorage } from "@/lib/auth";
import { ArrowLeft, ChevronDown, Loader2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

interface Notice { tone: "ok" | "error"; text: string }
const small: React.CSSProperties = { fontSize: 13, color: "var(--steel)" };
const linkBtn: React.CSSProperties = { background: "none", border: "none", color: "var(--danger)", fontSize: 13, padding: 0 };
const foldBtn: React.CSSProperties = { display: "flex", width: "100%", alignItems: "center", gap: 8, background: "none", border: "none",
                                       padding: "10px 0", margin: 0, font: "inherit", color: "inherit", textAlign: "left", cursor: "pointer" };

function Arrow({ open }: { open: boolean }) {                                                // G36-4
  return <ChevronDown size={18} aria-hidden="true" style={{ flexShrink: 0, color: "var(--steel)", transform: open ? "rotate(180deg)" : undefined }} />;
}

export default function ProduksiPage() {
  const [home, setHome] = useState<OperatorHome | null>(null);
  const [code, setCode] = useState<string>("");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [mode, setMode] = useState<"day" | "one">("day");                                  // G26-3
  const [listOpen, setListOpen] = useState(false);                                         // G36-4: "Sudah dicatat"
  const [dayOpen, setDayOpen] = useState<Record<string, boolean>>({});                     // jenis + date -> his choice

  const load = useCallback(async () => {
    try { setHome(await productionApi.home()); }
    catch (err) { setNotice({ tone: "error", text: errorMessage(err, "Data produksi tidak bisa dimuat. Periksa sinyal.") }); }
  }, []);
  useEffect(() => {
    if (!tokenStorage.getAccess()) { window.location.href = "/karyawan"; return; }
    load();
  }, [load]);

  if (!home) {
    return (
      <div style={{ paddingTop: 80, textAlign: "center", color: "var(--steel)" }}>
        {notice ? notice.text : <Loader2 size={22} style={{ animation: "spin 1s linear infinite" }} />}
        <div style={{ marginTop: 16 }}><Link href="/absen">Kembali ke absen</Link></div>
      </div>
    );
  }
  const jenis = home.jenis.find((j) => j.code === code) ?? home.jenis[0];
  const oneByOne = !!jenis?.ask_tool || !!jenis?.shared;                                    // G43-1b, G43-2b
  const shownMode = oneByOne ? "one" : mode;
  const tools = Array.from(new Set((jenis?.entries ?? []).map((x) => x.tool).filter((t): t is string => !!t)));

  const save = async (body: EntryBody): Promise<boolean> => {
    setNotice(null);
    try {
      const h = await productionApi.add(body);
      setHome(h);
      setNotice({ tone: "ok", text: h.message ?? "Tersimpan." });
      return true;
    } catch (err) {
      setNotice({ tone: "error", text: errorMessage(err, "Gagal menyimpan. Periksa sinyal lalu coba lagi.") });
      return false;
    }
  };
  const saveDay = async (body: DayBody): Promise<boolean> => {                             // G26-3
    setNotice(null);
    try {
      const h = await productionApi.saveDay(body);
      setHome(h);
      setNotice({ tone: "ok", text: h.message ?? "Tersimpan." });
      return true;
    } catch (err) {
      setNotice({ tone: "error", text: errorMessage(err, "Gagal menyimpan. Periksa sinyal lalu coba lagi.") });
      return false;
    }
  };
  const remove = async (x: ProdEntry) => {
    if (!window.confirm(`Hapus ${x.employee.full_name}, ${periodText(x.date, x.date)}, ${qtyText(x.quantity)} ${x.unit}?`)) return;
    setBusy(x.id); setNotice(null);
    try { const h = await productionApi.remove(x.id); setHome(h); setNotice({ tone: "ok", text: h.message ?? "Dihapus." }); }
    catch (err) { setNotice({ tone: "error", text: errorMessage(err, "Gagal menghapus. Coba lagi.") }); }
    finally { setBusy(null); }
  };

  // the entries by date, newest first, with the day's total
  const days: { date: string; total: number; items: ProdEntry[] }[] = [];
  for (const x of jenis?.entries ?? []) {
    let d = days.find((g) => g.date === x.date);
    if (!d) { d = { date: x.date, total: 0, items: [] }; days.push(d); }
    d.total += Number(x.quantity); d.items.push(x);
  }

  return (
    <div>
      <div style={{ background: "var(--midnight)", color: "#FFFFFF", borderRadius: 20, padding: "16px 20px 18px", marginBottom: 14 }}>
        <Link href="/absen" style={{ color: "#FFFFFF", fontSize: 13.5, fontWeight: 600, textDecoration: "none", display: "inline-flex", alignItems: "center", gap: 6 }}>
          <ArrowLeft size={16} /> Absen
        </Link>
        <div style={{ fontSize: 23, fontWeight: 800, marginTop: 10 }}>Produksi</div>
        <div style={{ fontSize: 13.5, color: "var(--on-dark-muted)" }}>{home.employee.full_name} · operator</div>
      </div>

      {notice && (
        <div style={{ background: notice.tone === "ok" ? "var(--workshop-lt)" : "#FDECEA", color: notice.tone === "ok" ? "var(--workshop)" : "var(--danger)",
                      padding: "12px 14px", borderRadius: 8, fontSize: 14, fontWeight: 600, marginBottom: 14 }}>{notice.text}</div>
      )}

      {!jenis ? (
        <div className="card" style={{ padding: 16 }}>Anda bukan operator produksi. Diatur HR di Pengaturan payroll.</div>
      ) : (
        <>
          {home.jenis.length > 1 && (
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
              {home.jenis.map((j) => (
                <button key={j.code} className={j.code === jenis.code ? "btn-rust" : "btn-ghost"} onClick={() => setCode(j.code)}
                        style={{ padding: "8px 14px" }}>{j.label}</button>
              ))}
            </div>
          )}
          <div className="card" style={{ padding: 16, marginBottom: 14 }}>
            <div className="label" style={{ marginBottom: 2 }}>{jenis.label}</div>
            {!oneByOne && (
            <div style={{ display: "flex", gap: 6, margin: "6px 0 8px" }}>                       {/* G26-3 */}
              <button className={mode === "day" ? "btn-rust" : "btn-ghost"} onClick={() => setMode("day")} style={{ padding: "6px 12px", fontSize: 13 }}>
                Isi per hari</button>
              <button className={mode === "one" ? "btn-rust" : "btn-ghost"} onClick={() => setMode("one")} style={{ padding: "6px 12px", fontSize: 13 }}>
                Per tiket / No. DO</button>
            </div>
            )}
            <div style={{ ...small, marginBottom: 10 }}>
              {oneByOne
                ? jenis.shared
                  ? <>Satu catatan = trip di satu rute: tanggal, rute, jumlah {jenis.unit}{jenis.ask_tool ? ", kendaraan" : ""}.</>
                  : <>Satu catatan = satu pekerjaan: tanggal, jumlah {jenis.unit}, alat / kendaraan, dan pekerjaannya.</>
                : shownMode === "day"
                ? <>Pilih tanggal, isi jumlah {jenis.unit} tiap orang hari itu, lalu Simpan. Kosongkan untuk menghapus.</>
                : <>Satu catatan = satu tiket, bisa dengan No. DO, dalam {jenis.unit}.</>} Hanya untuk yang berhak (diatur HR).
            </div>
            {jenis.people.length === 0 ? (
              <div style={small}>Belum ada yang berhak. Minta HR mengaturnya di Pengaturan payroll.</div>
            ) : shownMode === "day" ? (
              <ProductionDayGrid key={jenis.code} code={jenis.code} unit={jenis.unit} people={jenis.people} entries={jenis.entries}
                                 today={home.today} earliest={home.earliest} onSave={saveDay} />
            ) : (
              <ProductionEntryForm key={jenis.code} code={jenis.code} unit={jenis.unit} people={jenis.people}
                                   today={home.today} earliest={home.earliest} onSave={save}
                                   askTool={!!jenis.ask_tool} tools={tools}
                                   routes={jenis.shared ? jenis.routes ?? [] : []} />
            )}
          </div>

          <div className="card" style={{ padding: 16 }}>
            <button type="button" onClick={() => setListOpen(!listOpen)} aria-expanded={listOpen} aria-controls="sudah-dicatat"
                    style={{ ...foldBtn, padding: 0 }}>                                      {/* G36-4 */}
              <span style={{ flex: 1, minWidth: 0 }}>
                <span className="label" style={{ display: "block", marginBottom: 2 }}>Sudah dicatat (40 hari terakhir)</span>
                <span style={small}>
                  {days.length === 0 ? "Belum ada."
                    : <>{days.length} hari · terakhir {periodText(days[0].date, days[0].date)}: {qtyText(days[0].total)} {jenis.unit}</>}
                </span>
              </span>
              <Arrow open={listOpen} />
            </button>
            <div id="sudah-dicatat" hidden={!listOpen}>
            {days.map((d, i) => {
              const key = `${jenis.code} ${d.date}`;
              const open = dayOpen[key] ?? i === 0;
              const people = new Set(d.items.map((x) => x.employee.id)).size;
              return (
              <div key={d.date} style={{ borderTop: "1px solid var(--line)", marginTop: i === 0 ? 12 : 0 }}>
                <button type="button" onClick={() => setDayOpen({ ...dayOpen, [key]: !open })} aria-expanded={open} style={foldBtn}>
                  <span style={{ flex: 1, minWidth: 0, fontSize: 14 }}>
                    <b>{periodText(d.date, d.date)}</b> <span style={small}>· {people} orang</span>
                  </span>
                  <b style={{ fontSize: 14, whiteSpace: "nowrap" }}>{qtyText(d.total)} {jenis.unit}</b>
                  <Arrow open={open} />
                </button>
                {open && d.items.map((x) => (
                  <div key={x.id} style={{ padding: "8px 0", borderTop: "1px solid var(--line)", display: "flex", justifyContent: "space-between", gap: 8 }}>
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 14 }}>{x.employee.full_name}</div>
                      <div style={small}>
                        {x.route ? `${jenis.routes?.find((r) => r.code === x.route)?.name ?? x.route} · ` : ""}{x.ref ? `No. ${x.ref} · ` : ""}{x.tool ? `${x.tool} · ` : ""}{x.note ? `${x.note} · ` : ""}dicatat {x.entered_by}{x.source === "hr" ? " (HR)" : ""}
                      </div>
                    </div>
                    <div style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                      <div style={{ fontWeight: 700 }}>{qtyText(x.quantity)} {x.unit}</div>
                      {x.can_delete
                        ? <button style={linkBtn} disabled={busy !== null} onClick={() => remove(x)}>{busy === x.id ? "..." : "Hapus"}</button>
                        : <span style={small}>dikunci</span>}
                    </div>
                  </div>
                ))}
              </div>
              );
            })}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
