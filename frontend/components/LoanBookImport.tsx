"use client";
// =============================================================================
// G40-1 (22 Des 2026): "Upload buku pinjaman" on Payroll → Pinjaman & kasbon. HR's own Excel loan book (DKCB's
// "Pinjaman bulanan", another company's columns, or SeeGaji's template) → a preview → Simpan → SeeGaji's loans.
// Nothing is saved before Simpan; the latest upload can be undone. Rules: backend/apps/payroll/loan_book.py.
// Every change of a choice (sheet, header row, columns, month, a person, a monthly amount) asks the server again,
// so what is shown is always what Simpan will do.
// G40-1b (22 Des 2026): plain words. Status first, one sentence per row (the figures behind «Kenapa?»), the rows
// that change nothing folded away, a banner when that month's payroll already has deductions typed by hand, the
// totals box says who makes the difference, and a greyed Simpan says why.
// G40-1c (22 Des 2026): "Di buku" shows the whole line of the book also for a month already transferred.
// =============================================================================
import type { Employee } from "@/lib/api/hr";
import { readErrors } from "@/lib/api/hr";
import { BookChoice, BookField, BookOptions, BookResult, BookRow, BookStatus, BookUpload, loanBookApi } from "@/lib/api/payroll";
import { rupiah } from "@/lib/format";
import { Download, FileSpreadsheet, Loader2, RotateCcw, Upload, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";

// one word or two for HR; the same eight everywhere (the Panduan uses them too)
const STATUS: Record<BookStatus, { label: string; bg: string; fg: string }> = {
  baru:    { label: "Akan dibuat",          bg: "#DFF2E7",              fg: "#1E6B44" },
  berubah: { label: "Akan diubah",          bg: "var(--midnight-soft)", fg: "var(--midnight)" },
  sama:    { label: "Sudah sama",           bg: "var(--paper-3)",       fg: "var(--steel)" },
  lunas:   { label: "Tidak ada sisa",       bg: "var(--paper-3)",       fg: "var(--steel)" },
  kosong:  { label: "Tidak ada sisa",       bg: "var(--paper-3)",       fg: "var(--steel)" },
  lewati:  { label: "Dilewati",             bg: "var(--paper-3)",       fg: "var(--steel)" },
  cek:     { label: "Perlu keputusan HR",   bg: "var(--hazard-light)",  fg: "var(--hazard-dark)" },
  isi:     { label: "Isi potongan / bulan", bg: "var(--hazard-light)",  fg: "var(--hazard-dark)" },
  nama:    { label: "Pilih karyawan",       bg: "var(--danger-light)",  fg: "var(--danger)" },
  error:   { label: "Angka salah",          bg: "var(--danger-light)",  fg: "var(--danger)" },
};
const ORDER: BookStatus[] = ["nama", "error", "isi", "cek", "baru", "berubah", "sama", "lewati", "lunas", "kosong"];
const WAITING: BookStatus[] = ["nama", "error", "isi", "cek"];
const SHORT: Record<BookField, string> = {
  employee_no: "No. karyawan", name: "Nama", old: "Sisa lama", asked: "Pengajuan", approved: "Disetujui",
  deducted: "Dipotong", remaining: "Sisa terbaru", installment: "Potongan/bulan", note: "Catatan",
};
const MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"];

const monthText = (ym: string) => { const [y, m] = ym.split("-").map(Number); return `${MONTHS[m - 1]} ${y}`; };
const monthOnly = (ym: string) => MONTHS[Number(ym.split("-")[1]) - 1];
const addMonth = (ym: string, n: number) => {
  const [y, m] = ym.split("-").map(Number);
  const k = y * 12 + m - 1 + n;
  return `${Math.floor(k / 12)}-${String((k % 12) + 1).padStart(2, "0")}`;
};
const digits = (s: string) => s.replace(/\D/g, "");
const show = (s: string) => (s ? Number(s).toLocaleString("id-ID") : "");
const pill = (s: BookStatus) => (
  <span className="pill" style={{ fontSize: 11.5, background: STATUS[s].bg, color: STATUS[s].fg, fontWeight: 800, whiteSpace: "nowrap" }}>
    {STATUS[s].label}
  </span>
);
const link: CSSProperties = { background: "none", border: 0, padding: 0, color: "var(--midnight)", fontWeight: 700,
                                    fontSize: 12.5, textDecoration: "underline", cursor: "pointer" };

export default function LoanBookImport({ people, onClose, onSaved }: { people: Employee[]; onClose: () => void; onSaved: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [opt, setOpt] = useState<BookOptions>({});
  const [res, setRes] = useState<BookResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [setup, setSetup] = useState(false);                                           // sheet / header row open
  const [cols, setCols] = useState<Partial<Record<BookField, number>> | null>(null);   // the column picker, open
  const [remember, setRemember] = useState(true);
  const [why, setWhy] = useState<Record<number, boolean>>({});
  const [openQuiet, setOpenQuiet] = useState(false);
  const [openUnknown, setOpenUnknown] = useState(false);
  const [typed, setTyped] = useState<Record<string, string>>({});                    // "row:key" -> digits
  const [uploads, setUploads] = useState<BookUpload[] | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const loadUploads = useCallback(() => {
    loanBookApi.uploads().then(setUploads).catch(() => setUploads([]));
  }, []);
  useEffect(() => { loadUploads(); }, [loadUploads]);

  const run = useCallback(async (f: File, next: BookOptions) => {
    setBusy(true); setError(null); setDone(null);
    try {
      const r = await loanBookApi.run(f, next);
      setOpt(next); setRes(r);
      if (r.problem && !r.kind) { setSetup(true); setCols((c) => c ?? { ...r.columns }); }
    } catch (err) {
      setError(readErrors(err).summary || "File tidak bisa dibaca.");
    } finally { setBusy(false); }
  }, []);

  const reset = () => {
    setRes(null); setFile(null); setOpt({}); setCols(null); setSetup(false); setTyped({}); setWhy({});
    setOpenQuiet(false); setOpenUnknown(false);
    if (input.current) input.current.value = "";
  };
  const pick = (f: File | null) => {
    if (!f) return;
    reset(); setFile(f);
    run(f, {});
  };
  const again = (patch: Partial<BookOptions>) => { if (file) run(file, { ...opt, ...patch }); };
  const choose = (row: number, patch: BookChoice) => {
    const rows = { ...(opt.rows ?? {}) };
    rows[String(row)] = { ...(rows[String(row)] ?? {}), ...patch };
    again({ rows });
  };

  const save = async () => {
    if (!file || !res) return;
    setBusy(true); setError(null);
    try {
      const r = await loanBookApi.run(file, opt, true, res.checksum);
      reset();
      setDone(r.message ?? "Tersimpan.");
      loadUploads(); onSaved();
    } catch (err) {
      setError(readErrors(err).summary || "Gagal menyimpan. Coba lagi.");
    } finally { setBusy(false); }
  };

  const undo = async (u: BookUpload) => {
    if (!window.confirm(`Urungkan upload "${u.file}"? Pinjaman yang dibuat upload ini dihapus dan yang diubah kembali seperti sebelumnya.`)) return;
    setBusy(true); setError(null);
    try {
      const r = await loanBookApi.undo(u.id);
      setDone(r.message); loadUploads(); onSaved();
    } catch (err) {
      setError(readErrors(err).summary || "Gagal mengurungkan.");
    } finally { setBusy(false); }
  };

  const rows = res?.rows ?? [];
  const byOrder = (a: BookRow, b: BookRow) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || a.row - b.row;
  const unknown = rows.filter((r) => r.status === "kosong" && !r.employee);                 // nothing owed, name not found
  const quiet = rows.filter((r) => (r.status === "lunas" || r.status === "kosong") && r.employee && r.warnings.length === 0);
  const main = rows.filter((r) => !unknown.includes(r) && !quiet.includes(r)).sort(byOrder);
  const waiting = rows.filter((r) => WAITING.includes(r.status)).length;
  const monthly = res?.kind === "monthly";
  const months = res?.open_month ? Array.from({ length: 18 }, (_, i) => addMonth(res.open_month!, 3 - i)) : [];
  const header = (i?: number) => (i == null ? null : res?.headers.find((h) => h.index === i));
  const bookMonth = res?.month ?? "";

  const amountBox = (r: BookRow, key: "installment" | "installment_new", label: string) => {
    const id = `${r.row}:${key}`;
    const current = typed[id] ?? digits(opt.rows?.[String(r.row)]?.[key] ?? "");
    const apply = () => { if (current) choose(r.row, { [key]: current }); };
    return (
      <label key={key} style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13, marginTop: 6, marginRight: 10 }}>
        {label}
        <input className="input" inputMode="numeric" value={show(current)} placeholder="Rp …" disabled={busy}
               onChange={(e) => setTyped({ ...typed, [id]: digits(e.target.value) })} onBlur={apply}
               onKeyDown={(e) => { if (e.key === "Enter") apply(); }}
               style={{ width: 130, padding: "4px 8px", fontSize: 13, textAlign: "right" }} />
      </label>
    );
  };

  const personBox = (r: BookRow) => {
    const picked = opt.rows?.[String(r.row)]?.employee ?? "";
    const firstIds = new Set(r.candidates.map((c) => c.id));
    return (
      <select className="input" value={picked} disabled={busy} style={{ marginTop: 6, maxWidth: 260, padding: "4px 8px", fontSize: 13 }}
              onChange={(e) => choose(r.row, { employee: e.target.value })}>
        <option value="">{r.employee && r.status !== "lewati" ? `${r.employee.full_name}${r.match === "mirip" ? " (nama mirip)" : ""}` : "Pilih karyawan…"}</option>
        <option value="skip">Lewati baris ini</option>
        {r.candidates.length > 0 && <optgroup label="Nama mirip">
          {r.candidates.map((c) => <option key={c.id} value={c.id}>{c.full_name} · {c.employee_no}</option>)}
        </optgroup>}
        <optgroup label="Semua karyawan">
          {people.filter((p) => !firstIds.has(p.id)).map((p) => <option key={p.id} value={p.id}>{p.full_name} · {p.employee_no}</option>)}
        </optgroup>
      </select>
    );
  };

  const figures = (r: BookRow) => {
    const f = r.file;
    const n = (v?: string | null) => v != null && Number(v) !== 0;
    if (monthly) {                       // G40-1c: the whole line, as in the book; "→ sisa" when it is carried
      const parts = [["sisa lama", f.old], ["disetujui", f.approved], ["dipotong", f.deducted]]
        .filter(([, v]) => n(v as string)).map(([k, v]) => `${k} ${rupiah(v as string)}`);
      if (!parts.length && !n(f.remaining)) return "-";
      return parts.join(" · ") + (res?.paid ? ` → sisa ${rupiah(f.remaining ?? "0")}` : "");
    }
    const parts = [n(f.remaining) ? `sisa ${rupiah(f.remaining!)}` : null, n(f.installment) ? `${rupiah(f.installment!)}/bulan` : null].filter(Boolean);
    return parts.length ? parts.join(" · ") : "-";
  };

  const rowView = (r: BookRow) => {
    const chosen = opt.rows?.[String(r.row)];
    const details = [...r.why, ...r.warnings];
    const editable = r.status === "baru" || r.status === "berubah";
    return (
      <tr key={r.row}>
        <td style={{ width: 150 }}>{pill(r.status)}
          <div className="mono" style={{ fontSize: 11, color: "var(--steel)", marginTop: 4 }}>baris {r.row}</div></td>
        <td style={{ minWidth: 190 }}>
          <div style={{ fontWeight: 600 }}>{r.employee?.full_name ?? (r.file.name || r.file.employee_no)}</div>
          <div style={{ fontSize: 12, color: r.employee ? "var(--steel)" : "var(--danger)" }}>
            {r.employee
              ? <>{r.employee.employee_no}{r.match === "mirip" ? <> · di buku «{r.file.name}» <i>(nama mirip)</i></> : r.match === "chosen" ? " · dipilih HR" : ""}</>
              : r.status === "lewati" ? `di buku «${r.file.name}»` : "nama tidak dikenal"}
          </div>
          {(r.status === "nama" || r.status === "lewati" || r.match === "mirip" || r.match === "chosen") && personBox(r)}
        </td>
        <td style={{ fontSize: 13 }}>{figures(r)}
          {r.file.note && <div style={{ fontSize: 12, color: "var(--steel)", maxWidth: 230 }}>«{r.file.note}»</div>}
        </td>
        <td style={{ fontSize: 13.5, maxWidth: 440 }}>
          {r.text}{" "}
          {details.length > 0 && <button style={link} onClick={() => setWhy({ ...why, [r.row]: !why[r.row] })}>{why[r.row] ? "Tutup" : "Kenapa?"}</button>}
          {why[r.row] && (
            <ul style={{ margin: "6px 0 0", paddingLeft: 18, fontSize: 12.5, color: "var(--steel)" }}>
              {details.map((w, i) => <li key={i}>{w}</li>)}
            </ul>
          )}
          <div>
            {(r.needs.includes("installment") || (editable && r.needs_optional?.includes("installment")) || chosen?.installment)
              && amountBox(r, "installment", r.needs.includes("installment_new") ? "Pinjaman lama, per bulan:" : "Potong per bulan:")}
            {(r.needs.includes("installment_new") || chosen?.installment_new) && amountBox(r, "installment_new", "Kasbon / pinjaman baru, per bulan:")}
          </div>
        </td>
      </tr>
    );
  };

  const table = (list: BookRow[]) => (
    <div style={{ overflowX: "auto", marginTop: 8 }}>
      <table className="data-table">
        <thead><tr><th>Status</th><th>Karyawan</th><th>Di buku</th><th>Yang terjadi</th></tr></thead>
        <tbody>{list.map(rowView)}</tbody>
      </table>
    </div>
  );

  const gapNames = (res?.totals?.gap ?? []).map((g) => g.name);

  return (
    <div className="card" style={{ marginBottom: 14, padding: "16px 18px" }}>
      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
        <div>
          <div style={{ fontWeight: 700, color: "var(--midnight)", fontSize: 15, display: "flex", alignItems: "center", gap: 6 }}>
            <FileSpreadsheet size={16} /> Upload buku pinjaman (Excel)
          </div>
          <div style={{ fontSize: 13.5, color: "var(--steel)", marginTop: 4, maxWidth: 780, lineHeight: 1.5 }}>
            Pakai buku pinjaman HR apa adanya (.xlsx, .xls atau .csv), atau template SeeGaji. Hanya nama dan angka pinjaman
            yang dibaca; <b>gaji, rekening dan NIK tidak</b>. Belum ada yang disimpan sebelum Anda menekan <b>Simpan</b>.
          </div>
        </div>
        <button className="btn-ghost" onClick={onClose} aria-label="Tutup" style={{ padding: "4px 8px" }}><X size={15} /></button>
      </div>

      <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap", alignItems: "center" }}>
        <input ref={input} type="file" accept=".xlsx,.xls,.csv" style={{ display: "none" }} onChange={(e) => pick(e.target.files?.[0] ?? null)} />
        <button className="btn-rust" disabled={busy} onClick={() => input.current?.click()} style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <Upload size={15} /> {file ? "Ganti file" : "Pilih file"}
        </button>
        <button className="btn-ghost" disabled={busy} onClick={() => loanBookApi.template(res?.open_month).catch((err) => setError(readErrors(err).summary))}
                style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <Download size={15} /> Unduh template SeeGaji
        </button>
        {busy && <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} />}
      </div>

      {error && <div style={{ color: "var(--danger)", fontSize: 13.5, marginTop: 10 }}>{error}</div>}
      {done && <div style={{ background: "#DFF2E7", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13.5 }}>✓ {done}</div>}

      {res && (
        <div style={{ marginTop: 14 }}>
          {res.kind && res.month && (
            <span className="pill" style={{ fontSize: 11, fontWeight: 800, letterSpacing: ".05em", background: "var(--midnight)", color: "#fff" }}>
              {monthly ? `BUKU ${monthText(bookMonth).toUpperCase()} · GAJI ${res.paid ? "SUDAH" : "BELUM"} DITRANSFER`
                       : `SISA PINJAMAN · AWAL ${monthText(bookMonth).toUpperCase()}`}
            </span>
          )}
          {/* the file, as read */}
          <div style={{ fontSize: 13.5, marginTop: 8 }}>
            📄 <b>{res.file}</b> · sheet <b>{res.sheet}</b>{res.header_row ? <> · judul kolom di baris {res.header_row}</> : null}{" "}
            <button style={link} onClick={() => setSetup(!setup)}>{setup ? "Tutup" : "Ubah"}</button>
          </div>
          {res.kind && !cols && (
            <div style={{ marginTop: 6, fontSize: 12.5 }}>
              <span style={{ color: "var(--steel)" }}>Dibaca:</span>{" "}
              {res.fields.filter((f) => res.columns[f.key] != null).map((f) => (
                <span key={f.key} className="pill" style={{ fontSize: 12, marginRight: 4, background: "var(--paper-3)", fontWeight: 500 }}
                      title={header(res.columns[f.key])?.title}>
                  {f.key === "remaining" && !monthly ? "Sisa" : SHORT[f.key]} ← {header(res.columns[f.key])?.letter}
                </span>
              ))}
              <span style={{ color: "var(--steel)" }}> Gaji, jabatan, tanggal masuk: tidak dibaca.</span>
            </div>
          )}

          {setup && (
            <div style={{ background: "var(--paper)", borderRadius: 10, padding: "10px 12px", marginTop: 8, fontSize: 13.5, display: "flex", gap: 14, flexWrap: "wrap", alignItems: "center" }}>
              <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>Sheet
                <select className="input" value={res.sheet} disabled={busy || res.sheets.length < 2} style={{ padding: "3px 8px", fontSize: 13, width: "auto" }}
                        onChange={(e) => { setCols(null); again({ sheet: e.target.value, header_row: undefined, columns: undefined }); }}>
                  {res.sheets.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </label>
              <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>Judul kolom di
                <select className="input" value={res.header_row ?? ""} disabled={busy} style={{ padding: "3px 8px", fontSize: 13, maxWidth: 380, width: "auto" }}
                        onChange={(e) => { setCols(null); again({ header_row: Number(e.target.value) || undefined, columns: undefined }); }}>
                  {res.header_row == null && <option value="">Pilih baris…</option>}
                  {res.head_rows.map((h) => <option key={h.row} value={h.row}>baris {h.row}: {h.text}</option>)}
                </select>
              </label>
              {!cols && <button className="btn-ghost" style={{ padding: "3px 10px", fontSize: 12.5 }} onClick={() => setCols({ ...res.columns })}>Pilih kolom</button>}
            </div>
          )}

          {/* the column picker */}
          {cols && (
            <div style={{ border: "1.5px solid var(--marigold)", borderRadius: 10, padding: "12px 14px", marginTop: 10 }}>
              <div style={{ fontWeight: 700, color: "var(--midnight)" }}>Pilih kolom</div>
              <div style={{ fontSize: 13, color: "var(--steel)", margin: "2px 0 8px" }}>
                Wajib: <b>Nama</b> (atau No. karyawan) dan <b>Sisa</b>. Buku bulanan: <b>Sisa lama</b> dan <b>Dipotong</b>, lalu Disetujui bila ada.
              </div>
              {res.headers.length === 0 ? (
                <div style={{ fontSize: 13.5, color: "var(--hazard-dark)" }}>Pilih dulu baris judul kolom di atas.</div>
              ) : (
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 8 }}>
                  {res.fields.map((f) => (
                    <label key={f.key} style={{ fontSize: 13 }}>
                      <div className="label">{f.label}</div>
                      <select className="input" value={cols[f.key] ?? ""} style={{ width: "100%", padding: "4px 8px", fontSize: 13 }}
                              onChange={(e) => setCols({ ...cols, [f.key]: e.target.value === "" ? undefined : Number(e.target.value) })}>
                        <option value="">— tidak ada —</option>
                        {res.headers.map((h) => <option key={h.index} value={h.index}>{h.letter} · {h.title}</option>)}
                      </select>
                    </label>
                  ))}
                </div>
              )}
              <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13.5, marginTop: 10 }}>
                <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
                Ingat pilihan kolom ini untuk perusahaan ini (upload berikutnya langsung ke pratinjau)
              </label>
              <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
                <button className="btn-rust" disabled={busy || res.headers.length === 0}
                        onClick={() => { const c = Object.fromEntries(Object.entries(cols).filter(([, v]) => v != null)); again({ columns: c, remember }); setCols(null); }}>
                  Pakai kolom ini
                </button>
                {res.kind && <button className="btn-ghost" onClick={() => setCols(null)}>Batal</button>}
              </div>
            </div>
          )}

          {/* the month, as one question */}
          {res.kind && res.month && (
            <div style={{ marginTop: 12, fontSize: 13.5 }}>
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", fontWeight: 700 }}>
                {monthly ? "Buku bulan" : "Sisa ini di awal bulan gaji"}
                <select className="input" value={bookMonth} disabled={busy} style={{ padding: "3px 8px", fontSize: 13, fontWeight: 400, width: "auto" }}
                        onChange={(e) => again({ month: e.target.value, paid: undefined })}>
                  {(months.includes(bookMonth) ? months : [bookMonth, ...months]).map((m) => (
                    <option key={m} value={m}>{monthText(m)}{res.locked_months?.includes(m) ? " (payroll dikunci)" : ""}</option>
                  ))}
                </select>
              </div>
              {monthly && (
                <div style={{ marginTop: 8 }}>
                  <div style={{ fontWeight: 700 }}>Gaji {monthText(bookMonth)} sudah ditransfer?</div>
                  <label style={{ display: "block", marginTop: 4 }}>
                    <input type="radio" checked={!res.paid} disabled={busy} onChange={() => again({ paid: false })} />{" "}
                    <b>Belum</b> — sisa lama, kasbon dan potongan {monthOnly(bookMonth)} masuk payroll {monthText(bookMonth)}
                  </label>
                  <label style={{ display: "block", marginTop: 2 }}>
                    <input type="radio" checked={!!res.paid} disabled={busy} onChange={() => again({ paid: true })} />{" "}
                    <b>Sudah</b> — hanya sisanya dibawa ke payroll {monthText(addMonth(bookMonth, 1))}
                  </label>
                  {res.paid !== res.paid_suggested && (
                    <div style={{ fontSize: 12.5, color: "var(--hazard-dark)", marginTop: 2 }}>
                      Biasanya untuk bulan ini: «{res.paid_suggested ? "Sudah" : "Belum"}». Periksa lagi.</div>
                  )}
                </div>
              )}
            </div>
          )}

          {res.problem && (
            <div style={{ background: "var(--hazard-light)", color: "var(--hazard-dark)", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13.5 }}>
              {res.problem}
              {!res.kind && !cols && <button className="btn-ghost" style={{ marginLeft: 10, padding: "2px 10px", fontSize: 12.5 }} onClick={() => { setSetup(true); setCols({ ...res.columns }); }}>Pilih kolom</button>}
            </div>
          )}

          {/* that month's payroll already has deductions typed by hand */}
          {res.typed && res.typed.conflict > 0 && (
            <div style={{ background: "var(--hazard-light)", color: "var(--hazard-dark)", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13.5 }}>
              <b>⚠️ {res.typed.run} sudah memotong pinjaman yang diketik manual ({res.typed.conflict} orang).</b><br />
              Bulan itu sudah diurus, jadi buku {monthText(bookMonth)} bukan titik awal yang tepat. Pakai buku bulan terakhir yang gajinya
              <b> belum ditransfer</b> (pilih «Belum»), atau hapus dulu potongan manualnya di {res.typed.run}.
            </div>
          )}
          {res.typed && res.typed.replaced > 0 && (
            <div style={{ background: "var(--info-soft)", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13.5 }}>
              <b>ℹ️ {res.typed.run} punya potongan pinjaman yang diketik manual ({res.typed.replaced} orang).</b> Buku ini
              menggantikannya, jadi tidak ada yang terpotong dua kali.
            </div>
          )}

          {rows.length > 0 && res.totals && (
            <div style={{ background: res.totals.match && res.totals.deduct_match !== false ? "#DFF2E7" : "var(--info-soft)", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13.5 }}>
              <b>Cocokkan dengan Excel:</b> {monthly && !res.paid ? "sisa lama + disetujui" : "sisa"} di buku <b>{rupiah(res.totals.owed_file)}</b>
              {" · "}masuk SeeGaji <b>{rupiah(res.totals.owed_seegaji)}</b> {res.totals.match ? "✓ sama" : ""}
              {res.totals.deduct_file != null && (
                <div>Potongan {monthText(bookMonth)}: buku <b>{rupiah(res.totals.deduct_file)}</b> · SeeGaji <b>{rupiah(res.totals.deduct_seegaji!)}</b> {res.totals.deduct_match ? "✓" : ""}</div>
              )}
              {!res.totals.match && gapNames.length > 0 && (
                <div>Selisih <b>{rupiah(String(Number(res.totals.owed_file) - Number(res.totals.owed_seegaji)))}</b> = {gapNames.length} orang
                  belum beres ({gapNames.slice(0, 6).join(", ")}{gapNames.length > 6 ? ", …" : ""}).</div>
              )}
              {res.totals.others.length > 0 && (
                <div>Tidak ada di buku tapi punya pinjaman di SeeGaji (tidak diubah):{" "}
                  {res.totals.others.map((o) => `${o.full_name} ${rupiah(o.owed)}`).join(", ")}.</div>
              )}
            </div>
          )}

          {main.length > 0 && table(main)}
          {quiet.length > 0 && (
            <div style={{ background: "var(--paper)", borderRadius: 10, padding: "9px 12px", marginTop: 8, fontSize: 13, color: "var(--steel)" }}>
              ▸ <b>{quiet.length} orang</b> {monthly ? "lunas atau tanpa pinjaman" : "tanpa pinjaman"} — tidak ada yang berubah.{" "}
              <button style={link} onClick={() => setOpenQuiet(!openQuiet)}>{openQuiet ? "tutup" : "lihat"}</button>
              {openQuiet && table(quiet.slice().sort(byOrder))}
            </div>
          )}
          {unknown.length > 0 && (
            <div style={{ background: "var(--paper)", borderRadius: 10, padding: "9px 12px", marginTop: 8, fontSize: 13, color: "var(--steel)" }}>
              ▸ <b>{unknown.length} nama tidak dikenal</b>, tidak ada sisa ({unknown.slice(0, 3).map((r) => r.file.name).join(", ")}{unknown.length > 3 ? ", …" : ""}) — diabaikan.{" "}
              <button style={link} onClick={() => setOpenUnknown(!openUnknown)}>{openUnknown ? "tutup" : "lihat / pilih karyawan"}</button>
              {openUnknown && table(unknown)}
            </div>
          )}

          {rows.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <button className="btn-rust" disabled={busy || !res.will_save || !!res.problem} onClick={save}
                        style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  {busy && <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} />}
                  {res.will_save ? `Simpan ${res.will_save} orang` : "Simpan"}
                </button>
                <button className="btn-ghost" disabled={busy} onClick={reset}>Batal</button>
              </div>
              <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 6 }}>
                {!res.will_save
                  ? waiting > 0
                    ? "Belum ada yang bisa disimpan: selesaikan baris «Perlu keputusan HR», «Pilih karyawan» atau «Isi potongan», atau pilih buku bulan lain."
                    : "Tidak ada yang perlu disimpan: SeeGaji sudah sama dengan buku ini."
                  : <>Yang disimpan hanya baris <b>Akan dibuat</b> dan <b>Akan diubah</b>; payroll yang masih draft dihitung ulang.
                      {waiting > 0 && ` ${waiting} baris masih menunggu; bisa disimpan nanti dengan upload ulang (tidak menggandakan).`}</>}
              </div>
            </div>
          )}
        </div>
      )}

      {/* history */}
      {uploads && uploads.length > 0 && (
        <div style={{ marginTop: 16, borderTop: "1px solid var(--line)", paddingTop: 10 }}>
          <div style={{ fontWeight: 700, fontSize: 13.5, color: "var(--midnight)" }}>Riwayat upload</div>
          {uploads.map((u) => (
            <div key={u.id} style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", fontSize: 13, marginTop: 6 }}>
              <span style={{ color: u.undone ? "var(--steel)" : undefined, textDecoration: u.undone ? "line-through" : undefined }}>
                {new Date(u.at).toLocaleString("id-ID", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · {u.file}
                {u.book_label ? ` · buku ${u.book_label}` : ""} · {u.created} dibuat, {u.updated} diubah{u.typed ? `, ${u.typed} potongan manual diganti` : ""}
                {` · mulai ${u.start_label}`}{u.by ? ` · ${u.by}` : ""}
              </span>
              {u.undone ? <span style={{ color: "var(--steel)" }}>diurungkan</span>
                : u.can_undo ? (
                  <button className="btn-ghost" disabled={busy} onClick={() => undo(u)} style={{ padding: "2px 10px", fontSize: 12.5, display: "flex", alignItems: "center", gap: 4 }}>
                    <RotateCcw size={13} /> Urungkan
                  </button>
                ) : <span style={{ color: "var(--steel)", fontSize: 12.5 }}>{u.why_not}</span>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
