// =============================================================================
// === frontend/lib/guide/workerChapters.tsx ===
// G30-2 (10 Des 2026): Panduan on the worker's phone. Short, plain Bahasa. Never mentions pay: the phone does not
// show it. The kasbon box reads this company's kasbon rules (the worker's own /api/worker/kasbon/).
// =============================================================================
import { Chapter, Company, Note, Steps } from "@/components/guide/Guide";
import type { KasbonHome } from "@/lib/api/kasbon";
import { rp } from "@/lib/guide/rules";
import Link from "next/link";

export interface WorkerCtx { kasbon: KasbonHome | null }
const L = ({ href, children }: { href: string; children: React.ReactNode }) => <Link href={href} style={{ fontWeight: 600 }}>{children}</Link>;

function kasbonWorkerLines(k: KasbonHome | null): string[] | null {
  if (!k) return null;
  if (!k.enabled) return ["Pengajuan kasbon dari HP belum dibuka perusahaan. Untuk kasbon, hubungi HR."];
  const out = [`Diputuskan oleh ${k.rules.approver === "atasan_hr" && k.rules.atasan ? `atasan Anda (${k.rules.atasan}), lalu HR` : "HR"}.`];
  if (k.limit) out.push(`Batas kasbon sebulan: ${rp(k.limit)}${k.rules.above_limit === "block" ? "." : ". Lebih dari itu boleh diajukan, perlu persetujuan khusus."}`);
  if (k.rules.cutoff_day) out.push(`Uang yang diterima sampai tanggal ${k.rules.cutoff_day} dipotong di gajian bulan itu; sesudahnya di gajian berikutnya.`);
  if (!k.rules.installment) out.push("Pinjaman cicilan diajukan lewat HR.");
  return out;
}

export const WORKER_CHAPTERS: Chapter<WorkerCtx>[] = [
  {
    id: "masuk", title: "Masuk ke aplikasi",
    lead: "Nomor HP dan PIN 6 angka.",
    body: () => (
      <>
        <Steps>
          <li>Buka alamat SeeGaji dari HR, isi <b>nomor HP</b> dan <b>PIN</b>.</li>
          <li>PIN pertama diberikan HR langsung. Saat pertama masuk, Anda diminta membuat PIN sendiri.</li>
        </Steps>
        <Note><b>Jangan berikan PIN ke siapa pun</b>, termasuk teman kerja. Lupa PIN? Minta HR membuat PIN baru.</Note>
      </>
    ),
  },
  {
    id: "absen", title: "Absen masuk dan pulang",
    lead: "Bila perusahaan memakai absen HP.",
    body: () => (
      <Steps>
        <li>Di halaman <L href="/absen">Absen</L>, tekan <b>Masuk</b> saat datang dan <b>Pulang</b> saat pulang. Pindah tempat kerja: <b>Pindah lokasi</b>.</li>
        <li>HP mengambil foto wajah dan lokasi. Tidak ada sinyal? Absen disimpan di HP dan terkirim sendiri nanti.</li>
        <li>Lupa absen atau lupa finger? Pakai <b>Lupa finger</b>: pilih masuk / pulang, jamnya, dan alasannya. Atasan yang menyetujui.</li>
      </Steps>
    ),
  },
  {
    id: "terlambat", title: "Izin terlambat",
    lead: "Bila tahu akan datang terlambat.",
    body: () => (
      <Steps>
        <li>Buka <b>Izin terlambat</b> (boleh untuk hari ini atau hari lain).</li>
        <li>Isi <b>datang paling lambat jam</b> dan alasannya → kirim. Atasan menyetujui atau menolak.</li>
        <li>Disetujui dan Anda datang sampai jam itu: hari itu tidak dipotong ½ atau 1 hari karena terlambat.</li>
      </Steps>
    ),
  },
  {
    id: "cuti", title: "Cuti, sakit, izin",
    lead: "Ajukan dari HP; bisa dibatalkan selama belum diputuskan.",
    body: () => (
      <Steps>
        <li>Buka <L href="/absen/cuti">Cuti &amp; izin</L> → pilih jenisnya (cuti tahunan, sakit, cuti khusus, izin tanpa upah) dan tanggalnya.</li>
        <li>Sakit: lampirkan foto surat dokter bila ada.</li>
        <li>Lihat statusnya di halaman yang sama. Atasan Anda juga bisa menyetujui di HP-nya.</li>
      </Steps>
    ),
  },
  {
    id: "lembur", title: "Lembur",
    lead: "Rencana lembur dari atasan, dan lembur Anda.",
    body: () => (
      <Steps>
        <li>Buka <L href="/absen/lembur">Lembur</L>. Ada rencana lembur dari atasan? Tekan <b>Ikut lembur</b> (atau <b>Batal ikut</b> selama belum diputuskan).</li>
        <li><b>Lembur saya</b> menunjukkan lembur Anda yang sudah dicatat.</li>
      </Steps>
    ),
  },
  {
    id: "kasbon", title: "Kasbon",
    lead: "Ajukan dari HP; dipotong dari gaji setelah uangnya Anda terima.",
    body: (ctx) => (
      <>
        <Company lines={kasbonWorkerLines(ctx.kasbon)} />
        <Steps>
          <li>Buka <L href="/absen/kasbon">Kasbon</L> → isi jumlahnya dan keperluannya → <b>Ajukan</b>.</li>
          <li>HR / finance memutuskan jumlahnya; bisa lebih kecil dari yang diajukan. Ditolak? Alasannya tampil di HP.</li>
          <li>Setelah uangnya Anda terima, tertulis <b>Dicairkan</b> dan bulan gaji yang memotongnya.</li>
        </Steps>
      </>
    ),
  },
  {
    id: "gaji", title: "Gaji dan slip",
    lead: "Gaji tidak tampil di HP.",
    body: () => <p>Slip gaji dibagikan HR. Ada yang kurang jelas tentang potongan atau uang makan? Tanyakan ke HR; HR bisa melihat rincian setiap hari Anda.</p>,
  },
];
