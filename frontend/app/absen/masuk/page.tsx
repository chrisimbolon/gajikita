"use client";
// /absen/masuk — the old address of the worker login (G2a). G36-7 (21 Des 2026): the login is /karyawan now; this page
// only forwards there (PIN emails, slips and bookmarks made before keep working).
import Link from "next/link";
import { useEffect } from "react";

export default function OldWorkerLogin() {
  useEffect(() => { window.location.replace("/karyawan"); }, []);
  return (
    <div style={{ paddingTop: 80, textAlign: "center", color: "var(--steel)" }}>
      Membuka halaman login… <Link href="/karyawan">Buka di sini</Link>
    </div>
  );
}
