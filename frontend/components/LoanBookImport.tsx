"use client";
// =============================================================================
// G40-1 (22 Des 2026): "Upload buku pinjaman" on Payroll → Pinjaman & kasbon. HR's own Excel loan book (DKCB's
// "Pinjaman bulanan", another company's columns, or SeeGaji's template) → a preview → Simpan → SeeGaji's loans.
// Nothing is saved before Simpan; the latest upload can be undone. Rules: backend/apps/payroll/loan_book.py.
// Every change of a choice (sheet, header row, columns, month, a person, a monthly amount) asks the server again,
// so what is shown is always what Simpan will do.
// =============================================================================
import type { Employee } from "@/lib/api/hr";
import { readErrors } from "@/lib/api/hr";
import { BookChoice, BookField, BookOptions, BookResult, BookRow, BookStatus, BookUpload, loanBookApi } from "@/lib/api/payroll";
import { rupiah } from "@/lib/format";
import { Download, FileSpreadsheet, Loader2, RotateCcw, Upload, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

const STATUS: Record<BookStatus, { label: string; bg: string; fg: string }> = {
  baru:    { label: "baru",          bg: "var(--midnight-soft)", fg: "var(--midnight)" },
  berubah: { label: "berubah",       bg: "var(--midnight-soft)", fg: "var(--midnight)" },
  sama:    { label: "sama",          bg: "var(--paper-3)",       fg: "var(--steel)" },
  lunas:   { label: "lunas",         bg: "var(--paper-3)",       fg: "var(--steel)" },
  kosong:  { label: "tanpa pinjaman", bg: "var(--paper-3)",      fg: "var(--steel)" },
  lewati:  { label: "dilewati",      bg: "var(--paper-3)",       fg: "var(--steel)" },
  cek:     { label: "perlu dicek",   bg: "var(--hazard-light)",  fg: "var(--hazard-dark)" },
  isi:     { label: "isi potongan",  bg: "var(--hazard-light)",  fg: "var(--hazard-dark)" },
  nama:    { label: "nama?",         bg: "var(--danger-light)",  fg: "var(--danger)" },
  error:   { label: "angka salah",   bg: "var(--danger-light)",  fg: "var(--danger)" },
};
const ORDER: BookStatus[] = ["nama", "error", "isi", "cek", "baru", "berubah", "sama", "lunas", "kosong", "lewati"];
const ATTENTION: BookStatus[] = ["nama", "error", "isi", "cek", "baru", "berubah"];
const MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"];

const monthText = (ym: string) => { const [y, m] = ym.split("-").map(Number); return `${MONTHS[m - 1]} ${y}`; };
const addMonth = (ym: string, n: number) => {
  const [y, m] = ym.split("-").map(Number);
  const k = y * 12 + m - 1 + n;
  return `${Math.floor(k / 12)}-${String((k % 12) + 1).padStart(2, "0")}`;
};
const digits = (s: string) => s.replace(/\D/g, "");
const show = (s: string) => (s ? Number(s).toLocaleString("id-ID") : "");
const money = (v?: string | null) => (v == null ? "-" : rupiah(v));

export default function LoanBookImport({ people, onClose, onSaved }: { people: Employee[]; onClose: () => void; onSaved: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [opt, setOpt] = useState<BookOptions>({});
  const [res, setRes] = useState<BookResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [cols, setCols] = useState<Partial<Record<BookField, number>> | null>(null);   // the column picker, open
  const [remember, setRemember] = useState(true);
  const [all, setAll] = useState(false);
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
      if (r.problem && !r.kind) setCols((c) => c ?? { ...r.columns });
    } catch (err) {
      setError(readErrors(err).summary || "File tidak bisa dibaca.");
    } finally { setBusy(false); }
  }, []);

  const pick = (f: File | null) => {
    if (!f) return;
    setFile(f); setRes(null); setCols(null); setTyped({}); setAll(false);
    run(f, {});
  };
  const again = (patch: Partial<BookOptions>) => { if (file) run(file, { ...opt, ...patch }); };
  const choose = (row: number, patch: BookChoice | null) => {
    const rows = { ...(opt.rows ?? {}) };
    if (patch === null) delete rows[String(row)];
    else rows[String(row)] = { ...(rows[String(row)] ?? {}), ...patch };
    again({ rows });
  };

  const save = async () => {
    if (!file || !res) return;
    setBusy(true); setError(null);
    try {
      const r = await loanBookApi.run(file, opt, true, res.checksum);
      setDone(r.message ?? "Tersimpan.");
      setRes(null); setFile(null); setOpt({}); setCols(null); setTyped({});
      if (input.current) input.current.value = "";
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
  const attention = rows.filter((r) => ATTENTION.includes(r.status) || r.warnings.length > 0);
  const shown = (all ? rows : attention).slice().sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || a.row - b.row);
  const monthly = res?.kind === "monthly";
  const months = res?.open_month ? Array.from({ length: 18 }, (_, i) => addMonth(res.open_month!, 3 - i)) : [];
  const fieldLabel = (k: BookField) => res?.fields.find((f) => f.key === k)?.label ?? k;
  const header = (i?: number) => (i == null ? null : res?.headers.find((h) => h.index === i));

  const amountBox = (r: BookRow, key: "installment" | "installment_new", label: string) => {
    const id = `${r.row}:${key}`;
    const current = typed[id] ?? digits(opt.rows?.[String(r.row)]?.[key] ?? "");
    const apply = () => { if (current) choose(r.row, { [key]: current }); };
    return (
      <label key={key} style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13, marginTop: 6, marginRight: 10 }}>
        {label}
        <input className="input" inputMode="numeric" value={show(current)} placeholder="Rp per bulan" disabled={busy}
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
      <select className="input" value={picked} disabled={busy} style={{ marginTop: 6, maxWidth: 280, padding: "4px 8px", fontSize: 13 }}
              onChange={(e) => choose(r.row, e.target.value ? { employee: e.target.value } : { employee: "" })}>
        <option value="">{r.employee ? `${r.employee.full_name} (${r.match === "mirip" ? "mirip" : "cocok"})` : "Pilih karyawan…"}</option>
        <option value="skip">Lewati baris ini</option>
        {r.candidates.length > 0 && <optgroup label="Mirip">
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
    if (monthly) {
      const parts = [["lama", f.old], ["disetujui", f.approved], ["dipotong", f.deducted], ["sisa", f.remaining]]
        .filter(([, v]) => v != null && Number(v) !== 0).map(([k, v]) => `${k} ${rupiah(v as string)}`);
      return parts.length ? parts.join(" · ") : "-";
    }
    const parts = [f.remaining && Number(f.remaining) ? `sisa ${rupiah(f.remaining)}` : null,
                   f.installment && Number(f.installment) ? `${rupiah(f.installment)}/bulan` : null].filter(Boolean);
    return parts.length ? parts.join(" · ") : "-";
  };

  return (
    <div className="card" style={{ marginBottom: 14, padding: "16px 18px" }}>
      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12 }}>
        <div>
          <div style={{ fontWeight: 700, color: "var(--midnight)", fontSize: 15, display: "flex", alignItems: "center", gap: 6 }}>
            <FileSpreadsheet size={16} /> Upload buku pinjaman (Excel)
          </div>
          <div style={{ fontSize: 13.5, color: "var(--steel)", marginTop: 4, maxWidth: 780, lineHeight: 1.5 }}>
            Pakai buku pinjaman HR apa adanya (.xlsx, .xls atau .csv), atau template SeeGaji. SeeGaji hanya membaca nama dan
            angka pinjaman; <b>gaji, rekening dan NIK tidak dibaca</b>. Tidak ada yang disimpan sebelum Anda menekan <b>Simpan</b>,
            dan upload terakhir bisa diurungkan.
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
        {file && <span style={{ fontSize: 13.5 }}>{file.name}</span>}
        {busy && <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} />}
      </div>

      {error && <div style={{ color: "var(--danger)", fontSize: 13.5, marginTop: 10 }}>{error}</div>}
      {done && <div style={{ background: "var(--info-soft)", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13.5 }}>✓ {done}</div>}

      {res && (
        <div style={{ marginTop: 14 }}>
          {/* what was found */}
          <div style={{ background: "var(--paper)", borderRadius: 10, padding: "10px 12px", fontSize: 13.5, lineHeight: 1.6 }}>
            <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "center" }}>
              <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>Sheet
                <select className="input" value={res.sheet} disabled={busy || res.sheets.length < 2} style={{ padding: "3px 8px", fontSize: 13 }}
                        onChange={(e) => { setCols(null); again({ sheet: e.target.value, header_row: undefined, columns: undefined }); }}>
                  {res.sheets.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </label>
              <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>Baris judul kolom
                <select className="input" value={res.header_row ?? ""} disabled={busy} style={{ padding: "3px 8px", fontSize: 13, maxWidth: 360 }}
                        onChange={(e) => { setCols(null); again({ header_row: Number(e.target.value) || undefined, columns: undefined }); }}>
                  {res.header_row == null && <option value="">Pilih…</option>}
                  {res.head_rows.map((h) => <option key={h.row} value={h.row}>Baris {h.row}: {h.text}</option>)}
                </select>
              </label>
              {res.kind && !cols && (
                <button className="btn-ghost" style={{ padding: "3px 10px", fontSize: 12.5 }} onClick={() => setCols({ ...res.columns })}>Ubah kolom</button>
              )}
            </div>
            {res.kind && !cols && (
              <div style={{ marginTop: 6 }}>
                <b>Kolom yang dibaca:</b>{" "}
                {res.fields.filter((f) => res.columns[f.key] != null).map((f) => (
                  <span key={f.key} className="pill" style={{ fontSize: 12, marginRight: 6, background: "var(--paper-3)" }}>
                    {f.label} ← {header(res.columns[f.key])?.letter} «{header(res.columns[f.key])?.title}»
                  </span>
                ))}
                <span style={{ color: "var(--steel)" }}>Kolom lain (gaji, jabatan, tanggal masuk…) tidak dibaca.</span>
              </div>
            )}
          </div>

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

          {/* the month */}
          {res.kind && res.month && (
            <div style={{ marginTop: 10, fontSize: 13.5, display: "flex", flexWrap: "wrap", gap: 14, alignItems: "center" }}>
              <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
                {monthly ? "Buku ini untuk bulan gaji" : "Sisa ini di awal bulan gaji"}
                <select className="input" value={res.month} disabled={busy} style={{ padding: "3px 8px", fontSize: 13 }}
                        onChange={(e) => again({ month: e.target.value, paid: undefined })}>
                  {(months.includes(res.month) ? months : [res.month, ...months]).map((m) => (
                    <option key={m} value={m}>{monthText(m)}{res.locked_months?.includes(m) ? " (dikunci)" : ""}</option>
                  ))}
                </select>
              </label>
              {monthly && (
                <span style={{ display: "inline-flex", gap: 14, flexWrap: "wrap" }}>
                  <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
                    <input type="radio" checked={!res.paid} disabled={busy} onChange={() => again({ paid: false })} />
                    Belum digaji: dipotong di payroll {monthText(res.month)}
                  </label>
                  <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
                    <input type="radio" checked={!!res.paid} disabled={busy} onChange={() => again({ paid: true })} />
                    Sudah digaji: sisanya mulai {monthText(addMonth(res.month, 1))}
                  </label>
                </span>
              )}
            </div>
          )}
          {res.kind && monthly && (
            <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 4 }}>
              {res.paid
                ? "Hanya Sisa Pinjaman Terbaru yang dibawa ke SeeGaji. Kasbon bulan itu sudah dipotong di slip bulan itu."
                : "Sisa lama = pinjaman berjalan, Disetujui = kasbon / pinjaman baru bulan itu, Dipotong = potongan payroll bulan itu."}
              {res.paid !== res.paid_suggested && <b style={{ color: "var(--hazard-dark)" }}> Biasanya SeeGaji memilih «{res.paid_suggested ? "sudah" : "belum"} digaji» untuk bulan ini: periksa.</b>}
            </div>
          )}

          {res.problem && (
            <div style={{ background: "var(--hazard-light)", color: "var(--hazard-dark)", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13.5 }}>
              {res.problem}
              {!res.kind && !cols && <button className="btn-ghost" style={{ marginLeft: 10, padding: "2px 10px", fontSize: 12.5 }} onClick={() => setCols({ ...res.columns })}>Pilih kolom</button>}
            </div>
          )}

          {rows.length > 0 && (
            <>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 12 }}>
                {ORDER.filter((s) => res.counts[s]).map((s) => (
                  <span key={s} className="pill" style={{ fontSize: 12, background: STATUS[s].bg, color: STATUS[s].fg, fontWeight: 700 }}>
                    {res.counts[s]} {STATUS[s].label}
                  </span>
                ))}
              </div>

              {res.totals && (
                <div style={{ background: res.totals.match ? "var(--info-soft)" : "var(--hazard-light)", borderRadius: 10, padding: "10px 12px", marginTop: 10, fontSize: 13.5 }}>
                  <b>Cocokkan dengan Excel:</b> total {monthly && !res.paid ? "sisa lama + disetujui" : "sisa"} di file <b>{rupiah(res.totals.owed_file)}</b>
                  {" · "}di SeeGaji sesudah disimpan (awal {res.start_label}) <b>{rupiah(res.totals.owed_seegaji)}</b>{" "}
                  {res.totals.match ? "✓ sama" : "— berbeda: lihat baris yang belum beres di bawah."}
                  {res.totals.others.length > 0 && (
                    <div style={{ marginTop: 4 }}>
                      Tidak ada di file tapi punya pinjaman di SeeGaji (tidak diubah):{" "}
                      {res.totals.others.map((o) => `${o.full_name} ${rupiah(o.owed)}`).join(", ")}.
                    </div>
                  )}
                </div>
              )}

              <div style={{ display: "flex", gap: 8, marginTop: 12, fontSize: 13.5 }}>
                <button className={all ? "btn-ghost" : "btn-rust"} style={{ padding: "3px 10px", fontSize: 12.5 }} onClick={() => setAll(false)}>
                  Perlu dilihat ({attention.length})</button>
                <button className={all ? "btn-rust" : "btn-ghost"} style={{ padding: "3px 10px", fontSize: 12.5 }} onClick={() => setAll(true)}>
                  Semua baris ({rows.length})</button>
              </div>

              <div style={{ overflowX: "auto", marginTop: 8 }}>
                <table className="data-table">
                  <thead><tr><th>Baris</th><th>Nama di file → karyawan</th><th>Di buku</th><th>Yang terjadi</th><th /></tr></thead>
                  <tbody>
                    {shown.length === 0 && <tr><td colSpan={5} style={{ color: "var(--steel)" }}>Tidak ada yang perlu dilihat.</td></tr>}
                    {shown.map((r) => {
                      const st = STATUS[r.status];
                      const chosen = opt.rows?.[String(r.row)];
                      return (
                        <tr key={r.row}>
                          <td className="mono" style={{ fontSize: 12.5, color: "var(--steel)" }}>{r.row}</td>
                          <td style={{ minWidth: 200 }}>
                            <div style={{ fontWeight: 600 }}>{r.file.name || r.file.employee_no}</div>
                            <div style={{ fontSize: 12.5, color: r.employee ? "var(--steel)" : "var(--danger)" }}>
                              {r.employee ? `→ ${r.employee.full_name} · ${r.employee.employee_no}${r.match === "mirip" ? " (mirip)" : r.match === "chosen" ? " (dipilih)" : ""}`
                                          : r.status === "lewati" ? "dilewati" : "nama tidak dikenal"}
                            </div>
                            {(["nama", "lewati"].includes(r.status) || r.match === "mirip" || r.match === "chosen" || r.match === "ambiguous") && personBox(r)}
                          </td>
                          <td style={{ fontSize: 13, whiteSpace: "nowrap" }}>{figures(r)}
                            {r.file.note && <div style={{ fontSize: 12, color: "var(--steel)", whiteSpace: "normal", maxWidth: 240 }}>«{r.file.note}»</div>}
                          </td>
                          <td style={{ fontSize: 13, maxWidth: 460 }}>
                            {r.text}
                            {r.warnings.map((w, i) => <div key={i} style={{ fontSize: 12.5, color: "var(--hazard-dark)", marginTop: 2 }}>{w}</div>)}
                            {r.seegaji && ["cek", "berubah"].includes(r.status) && (
                              <div style={{ fontSize: 12, color: "var(--steel)", marginTop: 2 }}>SeeGaji sekarang: sisa {money(r.seegaji.owed)}</div>
                            )}
                            <div>
                              {(r.needs.includes("installment") || r.needs_optional?.includes("installment") || chosen?.installment)
                                && amountBox(r, "installment", r.needs.includes("installment_new") || chosen?.installment_new ? "Pinjaman lama: potong" : "Potong")}
                              {(r.needs.includes("installment_new") || chosen?.installment_new) && amountBox(r, "installment_new", "Kasbon / pinjaman baru: potong")}
                            </div>
                          </td>
                          <td><span className="pill" style={{ fontSize: 12, background: st.bg, color: st.fg, fontWeight: 700, whiteSpace: "nowrap" }}>{st.label}</span></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div style={{ display: "flex", gap: 8, marginTop: 12, alignItems: "center", flexWrap: "wrap" }}>
                <button className="btn-rust" disabled={busy || !res.will_save || !!res.problem} onClick={save}
                        style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  {busy && <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} />}
                  Simpan {res.will_save ?? 0} baris
                </button>
                <button className="btn-ghost" disabled={busy} onClick={() => { setRes(null); setFile(null); setOpt({}); if (input.current) input.current.value = ""; }}>Batal</button>
                <span style={{ fontSize: 12.5, color: "var(--steel)" }}>
                  Yang disimpan hanya baris <b>baru</b> dan <b>berubah</b>. Baris lain tidak diubah; payroll yang masih draft dihitung ulang.
                </span>
              </div>
            </>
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
                {u.book_label ? ` · buku ${u.book_label}` : ""} · {u.created} baru, {u.updated} diubah{u.typed ? `, ${u.typed} potongan manual diganti` : ""}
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
