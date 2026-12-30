// =============================================================================
// === frontend/lib/guide/workerChapters.tsx ===
// G30-2 (10 Des 2026): Panduan on the worker's phone. Short, plain Bahasa. Never mentions pay: the phone does not
// show it. The kasbon box reads this company's kasbon rules (the worker's own /api/worker/kasbon/).
// G30-3: "Untuk atasan" (only on an atasan's phone), tugas luar (DL) under Lembur, a loading state for the box.
// =============================================================================
import { Chapter, Company, Note, Steps } from "@/components/guide/Guide";
import type { KasbonHome } from "@/lib/api/kasbon";
import { rp } from "@/lib/guide/rules";
import Link from "next/link";

export interface WorkerCtx { kasbon: KasbonHome | null; loading: boolean; isAtasan: boolean }
const L = ({ href, children }: { href: string; children: React.ReactNode }) => <Link href={href} style={{ fontWeight: 600 }}>{children}</Link>;

function kasbonWorkerLines(k: KasbonHome | null, loading: boolean): string[] | null | undefined {
  if (!k) return loading ? undefined : null;
  if (!k.enabled) return ["Pengajuan kasbon dari HP belum dibuka perusahaan. Untuk kasbon, hubungi HR."];
  const out = [`Diputuskan oleh ${k.rules.approver === "atasan_hr" && k.rules.atasan ? `atasan Anda (${k.rules.atasan}), lalu HR` : "HR"}.`];
  if (k.limit) out.push(`Batas kasbon sebulan: ${rp(k.limit)}${k.rules.above_limit === "block" ? "." : ". Lebih dari itu boleh diajukan, perlu persetujuan khusus."}`);
  if (k.rules.ask_until_day) out.push(`Ajukan dari HP paling lambat tanggal ${k.rules.ask_until_day} tiap periode. Sesudah itu, hubungi HR.`);   // G37-K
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
          <li>Buka <b>seegaji.com/karyawan</b> (alamat dari HR), isi <b>nomor HP</b> dan <b>PIN</b>, lalu tekan <b>Login</b>.</li>
          <li>PIN pertama diberikan HR langsung, atau dikirim ke email Anda (berlaku 72 jam). Saat pertama masuk, Anda diminta membuat PIN sendiri.</li>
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
        <li>Lupa absen atau lupa finger? Pakai <b>Lupa finger</b>: pilih masuk / pulang, jamnya, dan alasannya. Atasan yang menyetujui.
          Batas tanggalnya tertulis di halaman itu. Data mesin finger untuk hari itu belum masuk? Tunggu dulu, lalu ajukan lagi.</li>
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
        <li>Hanya setengah hari? Untuk cuti tahunan dan izin tanpa upah, pilih <b>½ hari</b>, lalu <b>Pagi</b> (datang siang)
          atau <b>Siang</b> (pulang lebih awal), dan isi keterangannya. Tetap absen untuk setengah hari yang Anda masuk:
          tanpa tap sama sekali, setengah hari itu juga dipotong.</li>
        {/* G36-1 */}
        <li><b>Sisa cuti</b> tertulis di atas halaman itu. Setelah Anda memilih tanggal, terlihat juga sisanya kalau cuti itu
          diambil. Ada tulisan <b>pakai sampai</b>? Sesudah tanggal itu sisa cuti dari tahun tersebut hangus.</li>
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
    id: "tugas-luar", title: "Tugas luar (DL)",                                                          // G36-2
    lead: "Bekerja di luar: belanja alat, antar dokumen. Dihitung hadir penuh bila atasan setuju.",
    body: () => (
      <Steps>
        <li>Buka <L href="/absen/tugas-luar">Tugas luar (DL)</L> → <b>Ajukan tugas luar</b> → tanggal dan tugasnya → <b>Kirim ke atasan</b>.</li>
        <li>Atau dari kalender: tekan harinya (mis. yang tertulis <b>T</b> atau <b>A</b>), lalu <b>Tugas luar? Ajukan di sini</b>.</li>
        <li>Lupa mengajukan? Masih bisa sesudahnya; batas tanggalnya tertulis di halaman itu.</li>
      </Steps>
    ),
  },
  {
    id: "kasbon", title: "Kasbon",
    lead: "Ajukan dari HP; dipotong dari gaji setelah uangnya Anda terima.",
    body: (ctx) => (
      <>
        <Company lines={kasbonWorkerLines(ctx.kasbon, ctx.loading)} />
        <Steps>
          <li>Buka <L href="/absen/kasbon">Kasbon</L> → isi jumlahnya dan keperluannya → <b>Ajukan</b>.</li>
          <li>HR / finance memutuskan jumlahnya; bisa lebih kecil dari yang diajukan. Ditolak? Alasannya tampil di HP.</li>
          <li>Setelah uangnya Anda terima, tertulis <b>Dicairkan</b> dan bulan gaji yang memotongnya.</li>
        </Steps>
      </>
    ),
  },
  {
    id: "atasan", title: "Untuk atasan (SPV)",
    lead: "Yang perlu Anda putuskan untuk tim Anda.",
    show: (ctx) => ctx.isAtasan,
    body: () => (
      <>
        <p>Angka kuning di halaman <L href="/absen">Absen</L> = ada yang menunggu keputusan Anda.</p>
        <Steps>
          <li><L href="/absen/lembur">Lembur</L> → <b>Tim saya</b>: buat <b>Rencana lembur</b>; tim Anda klik <b>Ikut lembur</b> di HP-nya,
            lalu Anda <b>Setujui</b> atau <b>Tolak</b>. Lembur yang tidak direncanakan: <b>Catat dari log</b>.</li>
          <li><b>Verifikasi lembur</b> (di halaman yang sama): pilih jam lembur yang dibayar untuk setiap orang. Jam yang dikurangi wajib diberi alasan.</li>
          <li><L href="/absen/tugas-luar">Tugas luar (DL)</L>: pengajuan tim Anda. Setujui atau Tolak. Disetujui = hari itu dihitung hadir penuh.</li>
          <li><L href="/absen/finger">Lupa finger</L> dan <L href="/absen/terlambat">Izin terlambat</L>: permintaan tim Anda ada di halaman itu.</li>
          <li><L href="/absen/cuti">Cuti &amp; izin</L>: pengajuan tim Anda juga tampil di sana.</li>
          <li><L href="/absen/kasbon">Kasbon</L>: bila perusahaan memakai persetujuan atasan, pengajuan tim tampil di <b>Perlu keputusan Anda</b>.
            Disetujui = diteruskan ke HR; HR yang memutuskan jumlahnya.</li>
        </Steps>
        <Note>Putuskan sesuai yang benar-benar terjadi. Setiap keputusan tercatat dengan nama Anda.</Note>
      </>
    ),
  },
  {
    id: "gaji", title: "Gaji dan slip",
    lead: "Slip di HP menjelaskan dirinya sendiri: tanggal, jam dan hitungannya.",
    body: () => <><p>Slip gaji dibagikan HR, dan bila perusahaan memakainya juga ada di HP: kotak <b>Slip gaji</b> di Absen
      (angka tersembunyi sampai dibuka; «Unduh PDF» untuk menyimpannya). </p>
      <Steps>
        <li>Buka slipnya, lalu <b>tekan satu baris</b>, mis. Lembur, Uang makan atau Potongan keterlambatan.</li>
        <li>Terlihat tanggalnya, jamnya, dan hitungannya, mis. 4 kali × Rp 15.000.</li>
        <li>Bagian <b>Tidak dihitung</b> menunjukkan tanggal yang tidak masuk slip dan alasannya, mis. pulang sebelum jam uang makan.</li>
        <li>Ada yang tidak cocok? Sebutkan <b>tanggalnya</b> ke HR, supaya bisa langsung dicek.</li>
      </Steps>
      <Note>Slip dari payroll yang dikunci sebelum fitur ini ada tetap tampil tanpa rincian. «Jumlah ini diisi HR» berarti totalnya diketik HR,
        jadi tidak ada rincian per tanggal.</Note></>,
  },
];
