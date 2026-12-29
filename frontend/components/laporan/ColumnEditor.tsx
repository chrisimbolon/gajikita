"use client";
// =============================================================================
// === frontend/components/laporan/ColumnEditor.tsx ===
// G45-4b (29 Des 2026): «Atur kolom» of Laporan → Daftar gaji: tick, move and rename columns, saved as a view
// («tampilan») of the company. Backend payroll/report_views.py and report_columns.py; the groups keep their order there
// too. Moving works by dragging and with the arrows (keyboard, touch). Only what is shown changes, never the payroll.
// =============================================================================
import { readErrors } from "@/lib/api/hr";
import { ReportCatalog, ReportView, ViewColumn, laporanApi } from "@/lib/api/laporan";
import { ArrowDown, ArrowUp, GripVertical, Loader2, Pencil, Save, Trash2 } from "lucide-react";
import { useState } from "react";

interface Item { key: string; label: string; title: string; on: boolean; always: boolean; hint: string }
interface Group { key: string; title: string; items: Item[] }

/** The catalog with a view on top: its columns first, in its order, then what it leaves out. */
function start(catalog: ReportCatalog, columns: ViewColumn[]): Group[] {
  const parents = new Map(catalog.groups.flatMap((g) => g.columns.map((c) => [c.key, c.title] as const)));
  const place = new Map(columns.map((c, i) => [c.key, i] as const));
  return catalog.groups.map((g) => ({
    key: g.key, title: g.title,
    items: g.columns.map((c, i) => {
      const at = place.get(c.key);
      return { at: at ?? 1000 + i, item: {
        key: c.key, label: c.title, title: (at !== undefined && columns[at].title) || c.title, on: at !== undefined || c.always, always: c.always,
        hint: c.always ? "selalu tampil" : c.personal ? "data pribadi" : c.parent ? `dipisah dari ${parents.get(c.parent) ?? "kolomnya"}`
          : c.key === "thr" ? "muncul sendiri bila ada" : "" } };
    }).sort((a, b) => a.at - b.at).map((x) => x.item),
  }));
}
const chosen = (groups: Group[]): ViewColumn[] =>
  groups.flatMap((g) => g.items.filter((x) => x.on).map((x) => ({ key: x.key, title: x.title.trim() || x.label })));

export default function ColumnEditor({ catalog, view, onSaved, onDeleted, onClose }: {
  catalog: ReportCatalog; view: ReportView | null;            // null = a new view
  onSaved: (c: ReportCatalog & { saved: string; message: string }) => void; onDeleted: (c: ReportCatalog) => void; onClose: () => void;
}) {
  const [name, setName] = useState(view?.name ?? "");
  const [first] = useState(() => start(catalog, view?.columns ?? catalog.templates.full));
  const [groups, setGroups] = useState(first);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [drag, setDrag] = useState<{ group: string; key: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dirty = groups !== first || name !== (view?.name ?? "");

  const change = (group: string, fn: (items: Item[]) => Item[]) =>
    setGroups((all) => all.map((g) => (g.key === group ? { ...g, items: fn(g.items) } : g)));
  const patch = (group: string, key: string, p: Partial<Item>) => change(group, (l) => l.map((x) => (x.key === key ? { ...x, ...p } : x)));
  const move = (group: string, key: string, to: number) => change(group, (l) => {
    const from = l.findIndex((x) => x.key === key);
    if (from < 0 || to < 0 || to >= l.length || from === to) return l;
    const out = [...l];
    out.splice(to, 0, ...out.splice(from, 1));
    return out;
  });

  const save = async (asNew: boolean) => {
    setBusy(true); setError(null);
    try { onSaved(await laporanApi.saveView({ name, columns: chosen(groups), ...(view && !asNew ? { id: view.id } : {}) }, catalog.run)); }
    catch (err) { setError(readErrors(err).summary); setBusy(false); }
  };
  const remove = async () => {
    if (!view || !window.confirm(`Hapus tampilan «${view.name}»? Payroll dan laporan lain tidak berubah.`)) return;
    setBusy(true); setError(null);
    try { onDeleted(await laporanApi.deleteView(view.id, catalog.run)); }
    catch (err) { setError(readErrors(err).summary); setBusy(false); }
  };
  const close = () => { if (!dirty || window.confirm("Perubahan kolom belum disimpan. Tutup tanpa menyimpan?")) onClose(); };

  const icon = { background: "none", border: "none", padding: 3, cursor: "pointer", color: "var(--steel)", lineHeight: 0 } as const;
  const box = (g: Group) => (
    <section key={g.key} style={{ border: "1px solid var(--line)", borderRadius: 12, padding: "10px 12px", background: "#fff" }}>
      <h3 style={{ margin: "0 0 6px", fontSize: 14, fontWeight: 800, color: "var(--midnight)" }}>{g.title}</h3>
      {g.items.map((x, i) => (
        <div key={x.key} data-column={x.key}
             onDragOver={(e) => { if (drag?.group === g.key) { e.preventDefault(); if (drag.key !== x.key) move(g.key, drag.key, i); } }}
             onDrop={(e) => { e.preventDefault(); setDrag(null); }}
             style={{ display: "flex", alignItems: "center", gap: 7, padding: "4px 0", borderTop: "1px solid var(--line)", minHeight: 36,
                      background: drag?.key === x.key ? "var(--midnight-soft)" : undefined }}>
          <span draggable={!busy} title="Geser" aria-hidden style={{ cursor: "grab", color: "#A9B7C2", lineHeight: 0 }}
                onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", x.key); setDrag({ group: g.key, key: x.key }); }}
                onDragEnd={() => setDrag(null)}><GripVertical size={15} /></span>
          {renaming === x.key ? (
            <input className="input" autoFocus value={x.title} maxLength={40} aria-label={`Nama kolom ${x.label}`}
                   onChange={(e) => patch(g.key, x.key, { title: e.target.value })}
                   onBlur={() => { if (!x.title.trim()) patch(g.key, x.key, { title: x.label }); setRenaming(null); }}
                   onKeyDown={(e) => { if (e.key === "Enter" || e.key === "Escape") e.currentTarget.blur(); }}
                   style={{ flex: 1, minWidth: 0, padding: "4px 8px", fontSize: 13.5 }} />
          ) : (
            <label style={{ flex: 1, minWidth: 0, display: "flex", alignItems: "center", gap: 8, fontSize: 13.5, cursor: x.always ? "default" : "pointer" }}>
              <input type="checkbox" checked={x.on} disabled={x.always || busy} onChange={(e) => patch(g.key, x.key, { on: e.target.checked })} />
              <span style={{ minWidth: 0, color: x.on ? "var(--ink)" : "var(--steel)" }}>
                {x.title}
                {(x.hint || x.title !== x.label) && (
                  <span style={{ display: "block", fontSize: 11.5, color: "var(--steel)" }}>
                    {[x.title !== x.label && `nama asli: ${x.label}`, x.hint].filter(Boolean).join(" · ")}</span>
                )}
              </span>
            </label>
          )}
          <button type="button" style={icon} disabled={busy} title="Ganti nama" aria-label={`Ganti nama ${x.title}`} onClick={() => setRenaming(x.key)}><Pencil size={13} /></button>
          <button type="button" style={{ ...icon, opacity: i ? 1 : 0.3 }} disabled={busy || i === 0} aria-label={`Naikkan ${x.title}`} onClick={() => move(g.key, x.key, i - 1)}><ArrowUp size={14} /></button>
          <button type="button" style={{ ...icon, opacity: i < g.items.length - 1 ? 1 : 0.3 }} disabled={busy || i === g.items.length - 1}
                  aria-label={`Turunkan ${x.title}`} onClick={() => move(g.key, x.key, i + 1)}><ArrowDown size={14} /></button>
        </div>
      ))}
    </section>
  );
  const by = (key: string) => groups.filter((g) => g.key === key).map(box);

  return (
    <div className="card" style={{ padding: 16, marginBottom: 14 }}>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10, marginBottom: 12 }}>
        <label htmlFor="view-name" style={{ fontSize: 13.5, fontWeight: 700 }}>Nama tampilan</label>
        <input id="view-name" className="input" value={name} maxLength={40} onChange={(e) => setName(e.target.value)} placeholder="mis. Buku gaji HR"
               style={{ width: 230 }} />
        <span style={{ fontSize: 13, color: "var(--steel)" }}>Mulai dari:</span>
        <button type="button" className="btn-ghost tiny" disabled={busy} onClick={() => setGroups(start(catalog, catalog.templates.standard))}>Standar SeeGaji</button>
        <button type="button" className="btn-ghost tiny" disabled={busy} onClick={() => setGroups(start(catalog, catalog.templates.full))}>Buku gaji lengkap</button>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(290px, 1fr))", gap: 14, alignItems: "start" }}>
        {by("identity")}{by("A")}<div style={{ display: "grid", gap: 14 }}>{by("B")}{by("closing")}</div>
      </div>
      <div style={{ fontSize: 12.5, color: "var(--steel)", marginTop: 12 }}>
        Hanya tampilan yang berubah; hitungan payroll dan slip tetap. Kolom «dipisah dari …» mengambil jumlahnya dari kolom itu, jadi tidak
        dihitung dua kali. NIK, NPWP dan rekening disamarkan di layar, tertulis lengkap di Excel, dan unduhannya tercatat di Riwayat perubahan.
      </div>
      {error && <div role="alert" style={{ color: "var(--danger)", fontWeight: 700, fontSize: 13.5, marginTop: 10 }}>{error}</div>}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 12 }}>
        <button type="button" className="btn-rust" disabled={busy || !name.trim()} onClick={() => save(false)}>
          {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={15} />} Simpan tampilan</button>
        {view && <button type="button" className="btn-ghost" disabled={busy || !name.trim() || name.trim() === view.name} title="Ganti namanya dulu"
                         onClick={() => save(true)}>Simpan sebagai baru</button>}
        <button type="button" className="btn-ghost" disabled={busy} onClick={close}>Batal</button>
        {view && <button type="button" className="btn-ghost" disabled={busy} onClick={remove}
                         style={{ marginLeft: "auto", color: "var(--danger)", display: "inline-flex", alignItems: "center", gap: 6 }}><Trash2 size={14} /> Hapus tampilan</button>}
      </div>
    </div>
  );
}
