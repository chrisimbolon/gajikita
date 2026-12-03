"use client";
// =============================================================================
// === frontend/components/ProductionEntryForm.tsx ===
// G26-2 (3 Des 2026): one Produksi entry (date, person, quantity, No. DO, note). Used on the operator's phone
// (/absen/produksi) and by HR (/dashboard/produksi). After a save the date stays and the rest is cleared, so a
// day's tickets go in one after another; the person is cleared too, so a ticket never lands on the last name.
// The server checks everything again (backend/apps/payroll/production.py).
// =============================================================================
import { EntryBody, ProdPerson } from "@/lib/api/production";
import { Loader2, Plus } from "lucide-react";
import { useState } from "react";

const label: React.CSSProperties = { fontSize: 13, fontWeight: 600, marginBottom: 4 };
const field: React.CSSProperties = { width: "100%", fontSize: 15 };

/** what a quantity can hold: digits, comma, dot (mirrors piece_rates.parse_quantity, which decides) */
const cleanQty = (t: string) => t.replace(/[^\d.,]/g, "").slice(0, 10);

export default function ProductionEntryForm({ code, unit, people, today, earliest, onSave }: {
  code: string; unit: string; people: ProdPerson[]; today: string; earliest?: string;
  onSave: (body: EntryBody) => Promise<boolean>;                  // true = saved
}) {
  const [date, setDate] = useState(today);
  const [employee, setEmployee] = useState("");
  const [quantity, setQuantity] = useState("");
  const [ref, setRef] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const ready = !!date && !!employee && quantity.trim() !== "" && !busy;
  const save = async () => {
    setBusy(true);
    try {
      if (await onSave({ code, date, employee, quantity: quantity.trim(), ref: ref.trim(), note: note.trim() })) {
        setEmployee(""); setQuantity(""); setRef(""); setNote("");
      }
    } finally { setBusy(false); }
  };

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
        <label><div style={label}>Tanggal</div>
          <input className="input" type="date" value={date} max={today} min={earliest} style={field}
                 onChange={(e) => setDate(e.target.value)} /></label>
        <label><div style={label}>Jumlah ({unit})</div>
          <input className="input" inputMode="decimal" value={quantity} placeholder="mis. 7,5" style={{ ...field, textAlign: "right" }}
                 onChange={(e) => setQuantity(cleanQty(e.target.value))} /></label>
      </div>
      <label style={{ display: "block", marginTop: 8 }}><div style={label}>Nama</div>
        <select className="input" value={employee} style={field} onChange={(e) => setEmployee(e.target.value)}>
          <option value="">Pilih nama</option>
          {people.map((p) => <option key={p.id} value={p.id}>{p.full_name} ({p.employee_no})</option>)}
        </select></label>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 8 }}>
        <label><div style={label}>No. DO / tiket (boleh kosong)</div>
          <input className="input" value={ref} maxLength={40} style={field} onChange={(e) => setRef(e.target.value)} /></label>
        <label><div style={label}>Catatan (boleh kosong)</div>
          <input className="input" value={note} maxLength={200} style={field} onChange={(e) => setNote(e.target.value)} /></label>
      </div>
      <button className="btn-marigold" disabled={!ready} onClick={save}
              style={{ width: "100%", justifyContent: "center", padding: "12px 0", fontSize: 15, borderRadius: 12, marginTop: 10,
                       display: "flex", alignItems: "center", gap: 6 }}>
        {busy ? <Loader2 size={16} style={{ animation: "spin 1s linear infinite" }} /> : <Plus size={16} />} Simpan
      </button>
    </div>
  );
}
