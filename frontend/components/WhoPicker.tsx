"use client";
// =============================================================================
// === frontend/components/WhoPicker.tsx ===
// "Lokasi dan/atau karyawan tertentu": the same chooser for Kejadian (G17-2) and Hari libur (G45-5b).
// =============================================================================
import { Employee, Site } from "@/lib/api/hr";
import { useMemo, useState } from "react";

export interface WhoValue { site_ids: string[]; employee_ids: string[] }

export default function WhoPicker({ value, sites, people, onChange }: {
  value: WhoValue; sites: Site[]; people: Employee[]; onChange: (v: WhoValue) => void;
}) {
  const [search, setSearch] = useState("");
  const toggle = (key: keyof WhoValue, id: string) => {
    const list = value[key];
    onChange({ site_ids: value.site_ids, employee_ids: value.employee_ids,
               [key]: list.includes(id) ? list.filter((x) => x !== id) : [...list, id] });
  };
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = q ? people.filter((p) => `${p.full_name} ${p.employee_no}`.toLowerCase().includes(q)) : people;
    return list.slice(0, 60);
  }, [people, search]);

  return (
    <div style={{ marginTop: 10, padding: 12, border: "1px solid var(--line)", borderRadius: 10 }}>
      <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 6 }}>Lokasi (lokasi utama karyawan)</div>
      {sites.length === 0 ? (
        <div style={{ fontSize: 12.5, color: "var(--steel)" }}>Belum ada lokasi.</div>
      ) : (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {sites.map((s) => {
            const on = value.site_ids.includes(s.id);
            return (
              <button type="button" key={s.id} onClick={() => toggle("site_ids", s.id)} className="pill" aria-pressed={on}
                      style={{ border: "1px solid var(--line)", cursor: "pointer",
                               background: on ? "var(--workshop)" : "var(--paper-3)", color: on ? "#fff" : "var(--ink)" }}>
                {s.name}
              </button>
            );
          })}
        </div>
      )}
      <div style={{ fontSize: 12.5, fontWeight: 700, margin: "12px 0 6px" }}>
        Karyawan {value.employee_ids.length > 0 && <span style={{ color: "var(--steel)" }}>({value.employee_ids.length} dipilih)</span>}
      </div>
      <input className="input" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Cari nama atau no. karyawan" />
      <div style={{ maxHeight: 220, overflowY: "auto", marginTop: 6 }}>
        {shown.map((p) => (
          <label key={p.id} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13.5, padding: "4px 2px" }}>
            <input type="checkbox" checked={value.employee_ids.includes(p.id)} onChange={() => toggle("employee_ids", p.id)} />
            <span>{p.full_name} <span style={{ color: "var(--steel)", fontSize: 12 }}>{p.employee_no}</span></span>
          </label>
        ))}
      </div>
    </div>
  );
}
