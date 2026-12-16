"use client";
// =============================================================================
// /dashboard/profil-perusahaan — the company's logo, name, address and phone (G33-1, 16 Des 2026).
// Owner or admin only (the server checks too). The example at the bottom is the real top of the slip
// (components/payroll/SlipTop.tsx) with what is typed right now. Every change is in the audit log.
// =============================================================================
import HelpLink from "@/components/guide/HelpLink";
import SlipTop, { SLIP_TOP_CSS } from "@/components/payroll/SlipTop";
import { useAuth } from "@/context/AuthContext";
import { readErrors } from "@/lib/api/hr";
import { Organization, organizationsApi } from "@/lib/api/organizations";
import { ArrowLeft, Building2, ImageUp, Loader2, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

type Form = Pick<Organization, "name" | "address" | "phone">;
const formOf = (o: Organization): Form => ({ name: o.name, address: o.address, phone: o.phone });
const spin = <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} />;

export default function CompanyProfilePage() {
  const { organization, orgRole, updateOrganization } = useAuth();
  const manager = orgRole === "owner" || orgRole === "admin";
  const [form, setForm] = useState<Form | null>(null);
  const [busy, setBusy] = useState<"save" | "logo" | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const picker = useRef<HTMLInputElement>(null);

  // filled once: a new logo must not throw away a name or address that is still being typed
  useEffect(() => { if (organization) setForm((f) => f ?? formOf(organization)); }, [organization]);

  if (!organization) return <div className="card">Profil perusahaan belum bisa dibuka. Muat ulang halaman ini.</div>;
  if (!manager) return <div className="card">Hanya pemilik atau admin perusahaan yang bisa membuka profil perusahaan.</div>;
  if (!form) return spin;

  const saved = formOf(organization);
  const changed = (Object.keys(saved) as (keyof Form)[]).filter((k) => form[k] !== saved[k]);
  const set = (k: keyof Form, v: string) => { setForm({ ...form, [k]: v }); setMessage(null); setFields({}); };

  const run = async (what: "save" | "logo", work: () => Promise<Organization>, text: string) => {
    setBusy(what);
    setFields({});
    setMessage(null);
    try {
      const org = await work();
      updateOrganization(org);
      if (what === "save") setForm(formOf(org));                          // as the server keeps it (spaces tidied)
      setMessage({ ok: true, text });
    } catch (e) {
      const { fields: wrong, summary } = readErrors(e);
      setFields(wrong);
      setMessage({ ok: false, text: summary });
    } finally {
      setBusy(null);
    }
  };
  const save = (e: React.FormEvent) => {
    e.preventDefault();
    run("save", () => organizationsApi.update(Object.fromEntries(changed.map((k) => [k, form[k]]))), "Profil perusahaan tersimpan.");
  };
  const pick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";                                                    // so the same file can be chosen again
    if (file) run("logo", () => organizationsApi.uploadLogo(file), "Logo tersimpan. Slip dan menu di kiri sudah memakainya.");
  };
  const remove = () => {
    if (!window.confirm("Hapus logo perusahaan? Slip gaji akan dicetak tanpa logo.")) return;
    run("logo", () => organizationsApi.removeLogo(), "Logo dihapus.");
  };
  const wrong = (k: keyof Form) => fields[k] && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 3 }}>{fields[k]}</div>;
  const hint: React.CSSProperties = { fontSize: 12.5, color: "var(--steel)", marginTop: 3 };

  return (
    <div style={{ maxWidth: 900 }}>
      <style>{SLIP_TOP_CSS}</style>
      <Link href="/dashboard/pengaturan" style={{ fontSize: 13.5, display: "inline-flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
        <ArrowLeft size={14} /> Pengaturan
      </Link>
      <h1 className="display" style={{ fontSize: 28, marginBottom: 4, textTransform: "none" }}>
        Profil perusahaan<HelpLink to="profil-perusahaan" />
      </h1>
      <div style={{ color: "var(--steel)", marginBottom: 18 }}>
        Logo, nama dan alamat yang tampil di slip gaji. Hanya pemilik dan admin yang bisa mengubahnya.
      </div>

      {message && (
        <div role="status" style={{ background: message.ok ? "var(--workshop-lt)" : "var(--danger-light)", color: message.ok ? "var(--workshop)" : "var(--danger)",
                                    padding: "10px 14px", borderRadius: 8, fontWeight: 600, fontSize: 14, marginBottom: 14 }}>{message.text}</div>
      )}

      <section className="card" style={{ marginBottom: 14 }}>
        <div className="label" style={{ marginBottom: 8 }}>Logo</div>
        <div style={{ display: "flex", alignItems: "center", gap: 18, flexWrap: "wrap" }}>
          <div style={{ width: 168, height: 104, border: "1px solid var(--line)", borderRadius: 12, background: "#FFFFFF", padding: 12,
                        boxSizing: "border-box", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--steel-lt)" }}>
            {organization.logo
              ? <img src={organization.logo} alt={`Logo ${organization.name}`} style={{ maxWidth: "100%", maxHeight: "100%" }} />
              : <Building2 size={34} aria-label="Belum ada logo" />}
          </div>
          <div style={{ flex: "1 1 260px" }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <input ref={picker} type="file" accept="image/png,image/jpeg,image/webp" onChange={pick} aria-label="File logo" style={{ display: "none" }} />
              <button type="button" className="btn-rust" disabled={busy !== null} onClick={() => picker.current?.click()}
                      style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
                {busy === "logo" ? spin : <ImageUp size={15} />} {organization.logo ? "Ganti logo" : "Pilih logo"}
              </button>
              {organization.logo && (
                <button type="button" className="btn-ghost" disabled={busy !== null} onClick={remove}
                        style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
                  <Trash2 size={14} /> Hapus logo
                </button>
              )}
            </div>
            <div style={{ ...hint, marginTop: 8 }}>
              PNG atau JPG, paling besar 5 MB. PNG dengan latar transparan paling rapi. Logo langsung tersimpan.
            </div>
          </div>
        </div>
      </section>

      <form className="card" onSubmit={save} style={{ marginBottom: 14, display: "grid", gap: 14 }}>
        <label>
          <div className="label">Nama perusahaan</div>
          <input className="input" required maxLength={200} value={form.name} onChange={(e) => set("name", e.target.value)} style={{ width: "100%" }} />
          <div style={hint}>Juga dipakai di Daftar gaji, di menu kiri, dan di email PIN karyawan.</div>
          {wrong("name")}
        </label>
        <label>
          <div className="label">Alamat</div>
          <textarea className="input" rows={3} maxLength={300} value={form.address} onChange={(e) => set("address", e.target.value)}
                    placeholder="Jalan, kecamatan, kabupaten / kota" style={{ width: "100%" }} />
          {wrong("address")}
        </label>
        <label style={{ maxWidth: 320 }}>
          <div className="label">Telepon (boleh kosong)</div>
          <input className="input" maxLength={30} inputMode="tel" value={form.phone} onChange={(e) => set("phone", e.target.value)}
                 placeholder="0771 123456" style={{ width: "100%" }} />
          {wrong("phone")}
        </label>
        <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <button className="btn-rust" disabled={busy !== null || changed.length === 0} style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
            {busy === "save" && spin} Simpan
          </button>
          {changed.length > 0 && <span style={{ fontSize: 13, color: "var(--steel)" }}>Ada perubahan yang belum disimpan.</span>}
        </div>
      </form>

      <section className="card">
        <div className="label" style={{ marginBottom: 8 }}>Contoh di slip gaji</div>
        <div style={{ overflowX: "auto", paddingBottom: 4 }}>
          <div className="slip" style={{ borderBottom: "none" }}>
            <SlipTop company={{ ...form, logo: organization.logo }} period="26 November 2026 - 25 Desember 2026"
                     employee={{ full_name: "Nama Karyawan", position: "Jabatan", employee_no: "001" }} />
          </div>
        </div>
        <div style={{ ...hint, marginTop: 10 }}>
          Slip bulan lalu yang dicetak ulang juga memakai logo, nama dan alamat yang sekarang. Angka gajinya tidak berubah.
        </div>
      </section>
    </div>
  );
}
