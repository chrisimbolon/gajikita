"use client";
// =============================================================================
// === frontend/app/dashboard/riwayat/page.tsx ===
// G45-3b (29 Des 2026): Pengaturan → Riwayat perubahan. Who changed what, when, and in which role at that moment.
// Read only. HR, Admin and Pemilik (it holds wages): the server refuses a Staf HR, and lib/staff.ts doesn't open it.
// The dates, roles, parts and people to choose from come from the server (core/history_views.py).
// =============================================================================
import HelpLink from "@/components/guide/HelpLink";
import RoleBadge from "@/components/RoleBadge";
import { grouped, HistoryEntry, HistoryFilter, historyApi, HistoryPage } from "@/lib/api/history";
import { readErrors } from "@/lib/api/hr";
import { todayISO } from "@/lib/format";
import { ArrowLeft, ChevronDown, ChevronRight, Download, Loader2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

const WIB = "Asia/Jakarta";
const small: React.CSSProperties = { fontSize: 12.5, color: "var(--steel)" };
const field: React.CSSProperties = { padding: "7px 11px", fontSize: 13.5 };
const spin = { animation: "spin 1s linear infinite" };
const dayName = new Intl.DateTimeFormat("id-ID", { timeZone: WIB, weekday: "long", day: "numeric", month: "long", year: "numeric" });
const clock = new Intl.DateTimeFormat("en-GB", { timeZone: WIB, hour: "2-digit", minute: "2-digit" });

/** 30 days before a date (YYYY-MM-DD); dates only, so no time zone can shift it. */
function monthBefore(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d - 30));
  return `${t.getUTCFullYear()}-${String(t.getUTCMonth() + 1).padStart(2, "0")}-${String(t.getUTCDate()).padStart(2, "0")}`;
}

function Changes({ e }: { e: HistoryEntry }) {
  return (
    <>
      {e.changes.length > 0 && (
        <div className="log-changes">{e.changes.map((c, i) => (
          <div key={i}><span>{c.label}</span><span><s>{c.before}</s> → <b>{c.after}</b></span></div>))}</div>
      )}
      {e.note && <div style={{ ...small, fontSize: 13 }}>&ldquo;{e.note}&rdquo;</div>}
    </>
  );
}

function Line({ rows }: { rows: HistoryEntry[] }) {
  const [open, setOpen] = useState(false);
  const e = rows[0];
  return (
    <div className="log-row">
      <span className="log-time">{clock.format(new Date(e.at))}</span>
      <div className="log-who"><b>{e.actor}</b> <RoleBadge role={e.role} label={e.role_label} name={e.role_name} /></div>
      <span className="log-area">{e.area_label}</span>
      <div className="log-what">
        {rows.length === 1 ? <>{e.summary}<Changes e={e} /></> : (
          <>
            <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="log-more">
              {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />} {rows.length} perubahan sekaligus</button>
            {open ? rows.map((r) => <div key={r.id} style={{ marginTop: 4 }}>{r.summary}<Changes e={r} /></div>)
              : <div style={small}>{e.summary}, dan {rows.length - 1} lainnya</div>}
          </>
        )}
      </div>
    </div>
  );
}

export default function RiwayatPage() {
  const [f, setF] = useState<HistoryFilter>(() => {
    const to = todayISO();
    return { from: monthBefore(to), to, role: "", area: "", actor: "", q: "" };
  });
  const [typed, setTyped] = useState("");
  const [head, setHead] = useState<HistoryPage | null>(null);              // the first page: total and the choices
  const [rows, setRows] = useState<HistoryEntry[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [busy, setBusy] = useState<"" | "load" | "more" | "excel">("load");
  const [error, setError] = useState<string | null>(null);
  const turn = useRef(0);                                                  // only the newest answer counts

  const load = useCallback(async (filter: HistoryFilter) => {
    if (!filter.from || !filter.to) return;                                // a date being typed
    const mine = ++turn.current;
    setBusy("load"); setError(null);
    try {
      const page = await historyApi.page(filter);
      if (mine !== turn.current) return;
      setHead(page); setRows(page.entries); setNext(page.next);
    } catch (err) {
      if (mine !== turn.current) return;
      setRows([]); setNext(null); setError(readErrors(err).summary);
    }
    setBusy("");
  }, []);
  useEffect(() => { load(f); }, [f, load]);
  useEffect(() => {
    const t = setTimeout(() => setF((x) => (x.q === typed.trim() ? x : { ...x, q: typed.trim() })), 400);
    return () => clearTimeout(t);
  }, [typed]);

  const set = (patch: Partial<HistoryFilter>) => setF((x) => ({ ...x, ...patch }));
  const more = async () => {
    const mine = turn.current;
    setBusy("more"); setError(null);
    try {
      const page = await historyApi.page(f, next);
      if (mine !== turn.current) return;                                   // the choices changed meanwhile
      setRows((r) => [...r, ...page.entries]); setNext(page.next);
    } catch (err) { if (mine === turn.current) setError(readErrors(err).summary); }
    if (mine === turn.current) setBusy("");
  };
  const excel = async () => {
    setBusy("excel"); setError(null);
    try { await historyApi.excel(f); }
    catch { setError("File tidak bisa diunduh. Kalau perubahannya lebih dari 10.000, persempit tanggalnya."); }
    setBusy("");
  };

  const days: { name: string; groups: HistoryEntry[][] }[] = [];
  for (const g of grouped(rows)) {
    const name = dayName.format(new Date(g[0].at));
    if (days[days.length - 1]?.name === name) days[days.length - 1].groups.push(g); else days.push({ name, groups: [g] });
  }
  const chosen = f.role || f.area || f.actor || f.q;

  return (
    <div className="page-wide">
      <Link href="/dashboard/pengaturan" style={{ fontSize: 13.5, display: "inline-flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
        <ArrowLeft size={14} /> Pengaturan</Link>
      <h1 className="display" style={{ fontSize: 28, margin: "0 0 4px", textTransform: "none" }}>Riwayat perubahan <HelpLink to="riwayat-perubahan" /></h1>
      <p style={{ color: "var(--steel)", fontSize: 14, margin: "0 0 16px", maxWidth: 720 }}>
        Siapa mengubah apa, kapan, dan sebagai apa pada saat itu. Hanya bisa dilihat, tidak bisa diubah atau dihapus.</p>

      <div className="card" style={{ padding: 18 }} aria-busy={busy !== ""}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <input className="input" type="date" aria-label="Dari tanggal" value={f.from} max={f.to} style={{ ...field, width: 150 }} onChange={(e) => set({ from: e.target.value })} />
          <span style={small}>s/d</span>
          <input className="input" type="date" aria-label="Sampai tanggal" value={f.to} min={f.from} style={{ ...field, width: 150 }} onChange={(e) => set({ to: e.target.value })} />
          <select className="input" aria-label="Bagian" value={f.area} style={{ ...field, width: 190 }} onChange={(e) => set({ area: e.target.value })}>
            <option value="">Semua bagian</option>{head?.areas?.map((a) => <option key={a.key} value={a.key}>{a.label}</option>)}</select>
          <select className="input" aria-label="Yang mengubah" value={f.actor} style={{ ...field, width: 210 }} onChange={(e) => set({ actor: e.target.value })}>
            <option value="">Semua orang</option>
            {f.actor && !head?.people?.some((p) => p.id === f.actor) && <option value={f.actor}>(tidak ada di tanggal ini)</option>}
            {head?.people?.map((p) => <option key={p.id} value={p.id}>{p.name}{p.role_label && ` · ${p.role_label}`}</option>)}</select>
          <input className="input" type="search" aria-label="Cari" placeholder="Cari, mis. nama karyawan" value={typed} maxLength={80} style={{ ...field, width: 210 }} onChange={(e) => setTyped(e.target.value)} />
          <button className="btn-ghost" style={{ marginLeft: "auto", padding: "7px 13px", fontSize: 13 }} onClick={excel} disabled={busy !== "" || rows.length === 0}>
            {busy === "excel" ? <Loader2 size={14} style={spin} /> : <Download size={14} style={{ verticalAlign: "-2px" }} />} Unduh Excel</button>
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center", margin: "12px 0 0" }}>
          {[{ key: "", label: "Semua" }, ...(head?.roles ?? [])].map((r) => (
            <button key={r.key} className="btn-ghost tiny" style={{ marginLeft: 0 }} aria-pressed={f.role === r.key} onClick={() => set({ role: r.key })}>{r.label}</button>))}
          <span style={{ ...small, marginLeft: 6 }}>
            {busy === "load" ? <Loader2 size={14} style={spin} /> : head && !error ? `${(head.total ?? 0).toLocaleString("id-ID")} perubahan` : ""}</span>
        </div>

        {error && <div role="alert" style={{ color: "var(--danger)", fontSize: 14, marginTop: 14 }}>{error}</div>}
        {!error && busy !== "load" && rows.length === 0 && (
          <div style={{ color: "var(--steel)", fontSize: 14, padding: "26px 0 10px" }}>
            {chosen ? "Tidak ada perubahan untuk pilihan ini." : "Belum ada perubahan di tanggal ini."}</div>)}
        <div style={{ opacity: busy === "load" && rows.length ? 0.5 : 1 }}>
          {days.map((d) => (
            <section key={d.name}>
              <h2 className="log-day">{d.name}</h2>
              {d.groups.map((g) => <Line key={g[0].id} rows={g} />)}
            </section>))}
        </div>
        {next && !error && (
          <div style={{ textAlign: "center", paddingTop: 14 }}>
            <button className="btn-ghost" onClick={more} disabled={busy !== ""}>
              {busy === "more" && <Loader2 size={14} style={spin} />} Tampilkan 100 lagi</button></div>)}
      </div>
    </div>
  );
}
