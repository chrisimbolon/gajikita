"use client";
// =============================================================================
// === frontend/app/dashboard/akses/page.tsx ===
// G39-1 (23 Des 2026): Pengaturan → Akses pengguna. What each staff role may open, area by area (Tidak / Lihat /
// Ubah). The roles, the areas and their levels come from the server (backend/apps/organizations/access.py), which
// also checks them on every call; Pemilik and Admin change them, HR only reads. Money, payroll and Pengguna are
// never on the table. Design: akses_pengguna_rancangan.png.
// =============================================================================
import { readErrors } from "@/lib/api/hr";
import { AccessPage, AccessRoleRow, accessApi } from "@/lib/api/organizations";
import type { Level, Levels } from "@/lib/staff";
import { ArrowLeft, Loader2, Lock, Plus, RotateCcw, Save, Trash2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

const ORDER: Level[] = ["none", "view", "edit"];
const sub = { fontSize: 12, color: "var(--steel)" } as const;

export default function AksesPenggunaPage() {
  const [page, setPage] = useState<AccessPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const [key, setKey] = useState<string>("bawaan");
  const [draft, setDraft] = useState<Levels>({});
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [template, setTemplate] = useState("");

  const take = useCallback((p: AccessPage, pick?: string) => {
    setPage(p);
    const next = p.roles.find((r) => r.key === (pick ?? key)) ?? p.roles[0];
    setKey(next.key);
    setDraft(next.levels);
    setName(next.name);
    if (p.message) setFlash(p.message);
  }, [key]);

  useEffect(() => {
    accessApi.page().then((p) => take(p)).catch((e) => setError(readErrors(e).summary));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const role: AccessRoleRow | undefined = page?.roles.find((r) => r.key === key);
  const changed = useMemo(() => (role ? Object.keys(draft).filter((k) => draft[k] !== role.levels[k]) : []), [draft, role]);
  const renamed = !!role && name.trim() !== role.name;
  const groups = useMemo(() => {
    const out: { title: string; areas: AccessPage["areas"] }[] = [];
    for (const a of page?.areas ?? []) {
      const g = out.find((x) => x.title === a.group);
      if (g) g.areas.push(a); else out.push({ title: a.group, areas: [a] });
    }
    return out;
  }, [page]);

  if (error && !page) return <div className="card" style={{ color: "var(--danger)" }}>{error}</div>;
  if (!page || !role) return <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} />;
  const edit = page.can_edit;

  const choose = (r: AccessRoleRow) => {
    if ((changed.length || renamed) && !window.confirm("Perubahan peran ini belum disimpan. Tinggalkan?")) return;
    setKey(r.key); setDraft(r.levels); setName(r.name); setFlash(null); setError(null);
  };
  const run = async (job: () => Promise<AccessPage>, pick?: string) => {
    setBusy(true); setError(null); setFlash(null);
    try { const p = await job(); take(p, pick ?? p.key); }
    catch (e) { setError(readErrors(e).summary); }
    finally { setBusy(false); }
  };
  const save = () => run(() => accessApi.save(role.key, {
    ...(renamed ? { name: name.trim() } : {}),
    ...(changed.length ? { levels: Object.fromEntries(changed.map((k) => [k, draft[k]])) as Levels } : {}),
  }), role.key);
  const create = () => {
    if (!template) return;
    run(() => accessApi.create(template));
    setTemplate("");
  };
  const remove = () => {
    if (!window.confirm(`Hapus peran «${role.name}»? ${role.people.length ? `${role.people.join(", ")} kembali ke peran bawaan.` : ""}`)) return;
    run(() => accessApi.remove(role.key), "bawaan");
  };

  return (
    <div>
      <Link href="/dashboard/pengaturan" style={{ fontSize: 13.5, display: "inline-flex", alignItems: "center", gap: 4 }}>
        <ArrowLeft size={14} /> Pengaturan</Link>
      <h1 className="display" style={{ fontSize: 28, margin: "6px 0 4px", textTransform: "none" }}>Akses pengguna</h1>
      <p style={{ color: "var(--steel)", margin: "0 0 16px", fontSize: 14, maxWidth: 760 }}>
        Atur apa yang boleh dibuka setiap peran staf. Pemilik, Admin dan HR selalu bisa semua.
        {edit ? " Hanya Pemilik dan Admin yang bisa mengubah halaman ini; setiap perubahan dicatat."
              : " Hanya Pemilik dan Admin yang bisa mengubahnya."}
      </p>
      {error && <div className="card" style={{ color: "var(--danger)", marginBottom: 12 }}>{error}</div>}
      {flash && <div style={{ color: "var(--workshop)", fontWeight: 700, fontSize: 14, marginBottom: 12 }}>{flash}</div>}

      <div className="split" style={{ display: "grid", gridTemplateColumns: "260px minmax(0, 1fr)", gap: 16, alignItems: "start" }}>
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: "12px 14px", fontWeight: 800, color: "var(--midnight)" }}>Peran</div>
          {page.roles.map((r) => (
            <button key={r.key} onClick={() => choose(r)} style={{ display: "block", width: "100%", textAlign: "left", border: "none",
                    borderTop: "1px solid var(--line)", padding: "11px 14px", cursor: "pointer",
                    background: r.key === key ? "#F2F7FB" : "#FFFFFF", boxShadow: r.key === key ? "inset 3px 0 0 var(--marigold)" : "none" }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                <b style={{ color: "var(--midnight)" }}>{r.name}</b>
                {r.builtin && <span className="pill ok">Bawaan</span>}
              </div>
              <div style={sub}>{r.people.length ? `${r.people.length} pengguna · ${r.people.join(", ")}` : "0 pengguna"}</div>
            </button>
          ))}
          {edit && (
            <div style={{ padding: 12, borderTop: "1px solid var(--line)", display: "flex", gap: 6 }}>
              <select className="input" value={template} onChange={(e) => setTemplate(e.target.value)} aria-label="Template peran baru"
                      style={{ padding: "6px 8px", fontSize: 13 }}>
                <option value="">Peran baru dari template…</option>
                {page.templates.map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}
              </select>
              <button className="btn-ghost" disabled={busy || !template} onClick={create} aria-label="Buat peran"
                      style={{ padding: "6px 10px" }}><Plus size={15} /></button>
            </div>
          )}
        </div>

        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: 16, borderBottom: "1px solid var(--line)", display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            {edit ? (
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={60} aria-label="Nama peran"
                     style={{ fontWeight: 800, fontSize: 16, maxWidth: 320 }} />
            ) : <div style={{ fontWeight: 800, color: "var(--midnight)", fontSize: 17 }}>{role.name}</div>}
            <div style={{ ...sub, flex: 1, minWidth: 220 }}>
              Tidak = menu dan halaman tidak muncul · Lihat = hanya membaca · Ubah = boleh mengubah
            </div>
          </div>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <tbody>
              {groups.map((g) => [
                <tr key={g.title}><td colSpan={2} style={{ padding: "12px 16px 4px", fontSize: 11, fontWeight: 800, letterSpacing: ".08em",
                                                             color: "var(--steel)", background: "#FAFBFC", textTransform: "uppercase" }}>{g.title}</td></tr>,
                ...g.areas.map((a) => {
                  const now = draft[a.key] ?? "none";
                  const moved = now !== role.levels[a.key];
                  return (
                    <tr key={a.key} style={moved ? { background: "#FFF8E8", boxShadow: "inset 3px 0 0 var(--marigold)" } : undefined}>
                      <td style={{ padding: "9px 16px", borderTop: "1px solid #EEF2F5" }}>
                        <b style={{ color: "var(--midnight)" }}>{a.label}</b>
                        {a.hint && <div style={sub}>{a.hint}</div>}
                        {moved && <div style={{ fontSize: 11.5, color: "var(--marigold-ink)", fontWeight: 700, marginTop: 2 }}>
                          Diubah: {page.labels[role.levels[a.key]]} → {page.labels[now]} · belum disimpan</div>}
                      </td>
                      <td style={{ padding: "9px 16px", textAlign: "right", borderTop: "1px solid #EEF2F5", whiteSpace: "nowrap" }}>
                        <span role="radiogroup" aria-label={a.label}
                              style={{ display: "inline-flex", border: "1px solid #D5E0E8", borderRadius: 8, overflow: "hidden" }}>
                          {ORDER.map((lv) => {
                            const allowed = a.levels.includes(lv);
                            const on = now === lv;
                            return (
                              <button key={lv} role="radio" aria-checked={on} disabled={!edit || !allowed || busy}
                                      onClick={() => setDraft({ ...draft, [a.key]: lv })}
                                      style={{ padding: "6px 12px", fontSize: 12.5, fontWeight: 700, border: "none",
                                               borderRight: lv !== "edit" ? "1px solid #D5E0E8" : "none",
                                               cursor: edit && allowed ? "pointer" : "default",
                                               background: on ? (lv === "none" ? "#7A2E2E" : "var(--midnight)") : allowed ? "#FFFFFF" : "#F4F7F9",
                                               color: on ? "#FFFFFF" : allowed ? "var(--ink)" : "#B8C4CE" }}>
                                {page.labels[lv]}
                              </button>
                            );
                          })}
                        </span>
                      </td>
                    </tr>
                  );
                }),
              ])}
              <tr><td colSpan={2} style={{ padding: "12px 16px", background: "#F4F7F9", fontSize: 13, color: "var(--steel)" }}>
                <span style={{ display: "inline-flex", gap: 8, alignItems: "flex-start" }}>
                  <Lock size={14} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span><b style={{ color: "var(--midnight)" }}>Selalu hanya HR</b>: payroll, slip, gaji &amp; upah, rekening, BPJS,
                    pajak, kasbon &amp; pinjaman, Pengguna, Aturan vs UU. Peran staf tidak pernah melihat rupiah dan tidak
                    memutuskan hari dirinya sendiri.</span>
                </span>
              </td></tr>
            </tbody>
          </table>
          <div style={{ padding: "12px 16px", borderTop: "1px solid var(--line)" }}>
            <div style={{ ...sub, marginBottom: 10 }}><b style={{ color: "var(--midnight)" }}>Lokasi:</b> Semua lokasi
              <span style={{ color: "#9AA9B5" }}> (memilih lokasi tertentu: segera)</span></div>
            {edit && (
              <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                <button className="btn-rust" disabled={busy || (!changed.length && !renamed)} onClick={save}
                        style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  {busy ? <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> : <Save size={15} />} Simpan peran
                </button>
                <button className="btn-ghost" disabled={busy} onClick={() => setDraft(role.template_levels)}
                        style={{ display: "flex", alignItems: "center", gap: 6 }}><RotateCcw size={14} /> Isi dari template</button>
                {!role.builtin && (
                  <button className="btn-ghost" disabled={busy} onClick={remove}
                          style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--danger)" }}><Trash2 size={14} /> Hapus peran</button>
                )}
                <span style={sub}>
                  {changed.length || renamed
                    ? `${changed.length + (renamed ? 1 : 0)} perubahan · berlaku langsung untuk ${role.people.length ? role.people.join(", ") : "pengguna peran ini"}`
                    : "Belum ada perubahan."}
                </span>
              </div>
            )}
            <div style={{ ...sub, marginTop: 10 }}>
              Siapa memakai peran apa: <Link href="/dashboard/pengguna">Pengguna</Link> → «Peran akses» di setiap Staf HR.
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
