// =============================================================================
// === frontend/lib/guide/officeChapters.tsx ===
// G30-2 (10 Des 2026): Panduan for the office (HR, finance, admin). The same text for every company; the
// "Di perusahaan Anda" boxes read the company's own settings (lib/guide/rules.ts). When a feature changes, its
// chapter changes in the same patch.
// =============================================================================
import { Chapter, Company, Note, Picture, QA, Steps } from "@/components/guide/Guide";
import type { KasbonRulesJson } from "@/lib/api/kasbon";
import type { PayrollSettings } from "@/lib/api/payroll";
import { kasbonLines, lateLines, mealLines, nightLines, overtimeLines, periodLines } from "@/lib/guide/rules";
import Link from "next/link";

export interface OfficeCtx { s: PayrollSettings | null; kasbon: KasbonRulesJson | null; today: string }

const PAYROLL = "Pengaturan → Pengaturan payroll";
const L = ({ href, children }: { href: string; children: React.ReactNode }) => <Link href={href} style={{ fontWeight: 600 }}>{children}</Link>;
const lines = (ctx: OfficeCtx, f: (s: PayrollSettings) => string[]) => (ctx.s ? f(ctx.s) : null);

export const OFFICE_CHAPTERS: Chapter<OfficeCtx>[] = [
  {
    id: "mulai", title: "Mulai di sini",
    lead: "Isi menu di kiri, dan apa yang diatur sekali saja.",
    body: () => (
      <>
        <p>Menu di kiri dibagi tiga:</p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.6 }}>
          <li><b>Kerja harian</b>: absensi dan semua yang perlu dicek HR: Perlu Tinjau, Catatan HR, Kejadian, Lembur, Cuti &amp; Izin.</li>
          <li><b>Gaji</b>: Payroll (termasuk Pinjaman &amp; kasbon), Laporan, Produksi.</li>
          <li><b>Orang</b>: data karyawan, gaji pokok, BPJS, shift, atasan, login HP.</li>
        </ul>
        <p><b>Pengaturan</b> (paling bawah) berisi yang diatur sekali: pengguna kantor, lokasi absen, shift, aturan gaji, cuti.
          Perubahan pengaturan berlaku untuk payroll yang masih <i>draft</i>. Payroll yang sudah dikunci tidak pernah berubah.</p>
        <Note>Angka kuning di menu (mis. di <b>Payroll</b>) = ada yang menunggu Anda, misalnya pengajuan kasbon dari HP.</Note>
      </>
    ),
  },
  {
    id: "bulanan", title: "Siklus bulanan HR (sebelum gajian)",
    lead: "Urutan kerja dari data absen sampai slip gaji. Ikuti dari atas; yang tidak diubah mengikuti aturan perusahaan.",
    body: (ctx) => (
      <>
        <Company lines={lines(ctx, periodLines)} where={PAYROLL} />
        <h3 style={{ fontSize: 16, margin: "14px 0 4px" }}>1. Data absen masuk</h3>
        <Steps>
          <li>Buka <L href="/dashboard/absensi/tinjau">Perlu Tinjau</L> → langkah <b>File mesin</b> → <b>Import file mesin</b>.
            Disarankan dua kali sebulan, supaya pekerjaan akhir bulan tidak menumpuk.</li>
          <li>Karyawan yang absen lewat HP tidak perlu di-import: tap-nya langsung masuk.</li>
        </Steps>
        <h3 style={{ fontSize: 16, margin: "14px 0 4px" }}>2. Catatan dari buku (bila banyak)</h3>
        <Steps>
          <li>Buka <L href="/dashboard/absensi/catatan-hr">Catatan HR</L> → unduh template Excel.</li>
          <li>Satu baris per hari: tanggal, no. karyawan, <b>apa yang terjadi</b> (pilih dari daftar), jam bila perlu, lembur, alasan.</li>
          <li>Unggah → periksa <b>Pratinjau</b> (rupiah sebelum dan sesudah per orang) → <b>Simpan</b>.</li>
        </Steps>
        <Picture of="Catatan HR: pratinjau sebelum disimpan" />
        <h3 style={{ fontSize: 16, margin: "14px 0 4px" }}>3. Siap gajian? (Perlu Tinjau)</h3>
        <p>Halaman ini menuntun langkah demi langkah dengan bilah kemajuan &ldquo;x dari y langkah beres&rdquo;:</p>
        <Steps>
          <li><b>Ada kejadian?</b> (mati listrik, mesin rusak) dan <b>Tidak perlu absen / sudah keluar?</b>: tandai orang atau hari yang tidak wajib absen.</li>
          <li><b>Lembur</b>: putuskan dibayar atau tidak, dan berapa jam (atau ambil dari file rekap).</li>
          <li><b>Lupa tap</b> dan <b>Terlambat &amp; pulang cepat</b>: buka orangnya, centang harinya, lalu pilih{" "}
            <b>Potong sesuai aturan</b> (memang dipotong), <b>Maafkan</b> (ada alasan), atau <b>Tugas luar</b> (dihitung hadir penuh).
            Bila banyak hari, pakai <b>Catatan HR</b>.</li>
          <li><b>Tidak cocok</b>: dua hal yang tidak mungkin sama-sama benar (mis. masuk padahal cuti). Perbaiki, atau pilih <b>Sudah benar</b>.</li>
          <li><b>Saran SeeGaji</b>: misalnya tap 02:00 yang sebenarnya jam pulang malam sebelumnya. HR yang memutuskan.</li>
        </Steps>
        <Note>Setiap tombol massal punya <b>Urungkan</b>, dan semua perubahan tercatat (siapa, kapan, apa).</Note>
        <h3 style={{ fontSize: 16, margin: "14px 0 4px" }}>4. Payroll</h3>
        <Steps>
          <li><L href="/dashboard/payroll">Payroll</L> → pilih bulan → <b>Buat &amp; hitung</b>.</li>
          <li><b>Item manual</b>: insentif, kubikasi yang dari nota, potongan lain. Kolom baru: <b>+ Kolom</b>.</li>
          <li>Setelah absensi diubah: <b>Hitung ulang</b>.</li>
          <li>Periksa tanda ⚠ (peringatan) dan beberapa slip. Daftar gaji Excel: <L href="/dashboard/laporan">Laporan</L>.</li>
          <li><b>Kunci</b> bila sudah benar. Setelah dikunci, angka tidak berubah lagi.</li>
        </Steps>
        <Picture of="Payroll: daftar slip dan tombol Hitung ulang" />
      </>
    ),
  },
  {
    id: "satu-hari", title: "Memutuskan satu hari",
    lead: "Untuk satu orang, satu tanggal: “Apa yang terjadi hari ini?”",
    body: () => (
      <>
        <p>Buka <b>Karyawan → Ringkasan</b> orangnya (atau klik namanya di Perlu Tinjau), lalu klik tanggalnya. Pilih yang benar-benar terjadi:</p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.65 }}>
          <li><b>Biarkan sesuai aturan</b>: data mesin benar; potongan mengikuti aturan perusahaan.</li>
          <li><b>Kerja biasa, tapi jam di mesin salah / tidak tercatat</b>: isi jam masuk dan pulang yang benar.</li>
          <li><b>Terlambat / pulang cepat ada alasan</b>: tidak dipotong (alasan wajib).</li>
          <li><b>Tugas luar</b>: dihitung hadir penuh (belanja, antar dokumen…).</li>
          <li><b>Tidak masuk / pulang: sakit, izin, cuti</b>: pilih jenisnya, 1 hari atau ½ hari. Sakit: ada surat dokter atau tidak.</li>
          <li><b>Salah tap / bukan dia</b>: tap itu diabaikan.</li>
        </ul>
        <p>Sebelum <b>Simpan</b>, kotak <b>Akibatnya</b> menunjukkan rupiah sebelum → sesudah. Lembur tetap bisa diputuskan di kotak yang sama.</p>
        <Picture of="Kotak “Apa yang terjadi hari ini?” dengan Akibatnya" />
      </>
    ),
  },
  {
    id: "kasbon", title: "Kasbon dari HP (HR & finance)",
    lead: "Karyawan mengajukan di HP; HR / finance memutuskan jumlahnya; dipotong setelah uangnya diserahkan.",
    body: (ctx) => (
      <>
        <Company lines={ctx.kasbon ? kasbonLines(ctx.kasbon) : null} where="Pengaturan → Pengaturan payroll → Pengajuan kasbon dari HP" />
        <Steps>
          <li>Pengajuan baru: angka kuning di <b>Payroll</b>. Buka <L href="/dashboard/payroll/pinjaman">Payroll → Pinjaman &amp; kasbon</L>.</li>
          <li>Di setiap pengajuan terlihat gaji bersih orang itu di payroll draft bulan itu, dan tanda merah bila melebihi batas.</li>
          <li><b>Setujui &amp; cairkan</b>: isi <b>Jumlah disetujui</b> (boleh lebih kecil dari yang diajukan, tidak boleh lebih besar),
            tanggal uang diserahkan, tunai / transfer. Kasbon langsung masuk payroll.</li>
          <li><b>Setujui saja</b>: uangnya diserahkan nanti; klik <b>Cairkan</b> saat itu. Sebelum dicairkan, tidak ada yang dipotong.</li>
          <li><b>Tolak</b>: tulis alasannya; karyawan membacanya di HP.</li>
        </Steps>
        <Note>Pinjaman cicilan (jumlah besar) dicatat HR sendiri: <b>Pinjaman &amp; kasbon → Pinjaman baru</b>.
          Payroll memotong cicilannya setiap bulan dan slip menampilkan sisa pinjaman.</Note>
      </>
    ),
  },
  {
    id: "kenapa", title: "Kenapa angkanya begini?",
    lead: "Pertanyaan yang paling sering, dijawab dengan aturan perusahaan Anda sendiri.",
    body: (ctx) => (
      <>
        <QA q="Kenapa dipotong per menit, atau ½ hari karena terlambat?">
          <Company lines={lines(ctx, (s) => lateLines(s, ctx.today))} where={`${PAYROLL} → Uang makan & keterlambatan, Terlambat lama & pulang cepat`} />
          Tidak mau dipotong untuk hari tertentu? Di Perlu Tinjau pilih <b>Maafkan</b> atau <b>Tugas luar</b>, atau di kotak hari pilih alasannya.
        </QA>
        <QA q="Kenapa uang makan dapat / tidak dapat?">
          <Company lines={lines(ctx, mealLines)} where={`${PAYROLL} → Uang makan & keterlambatan`} />
        </QA>
        <QA q="Bagaimana lembur dihitung?">
          <Company lines={lines(ctx, overtimeLines)} where={`${PAYROLL} → Lembur`} />
        </QA>
        <QA q="Lembur sampai lewat tengah malam: besoknya masuk jam berapa?">
          <Company lines={lines(ctx, nightLines)} where={`${PAYROLL} → Lembur sampai lewat tengah malam`} />
        </QA>
        <QA q="Kenapa orang ini tidak pernah dipotong walau tidak tap?">
          Kemungkinan ia punya periode <b>tidak wajib absen</b> (mis. security, kebijakan perusahaan): setiap hari kerja dihitung hadir,
          tanpa denda, lembur dan uang makan dari tap. Lihat di <b>Karyawan</b>; bisa diakhiri kapan saja.
        </QA>
        <QA q="Karyawan keluar di tengah bulan?">
          Isi <b>Tanggal keluar</b> di Karyawan. Hari-hari setelah tanggal itu dalam periode gaji tidak dibayar (dipotong per hari kalender).
          Untuk pesangon / uang pisah: <b>Karyawan → Hitung hak akhir</b>.
        </QA>
        <QA q="Angka di SeeGaji beda dengan hitungan manual?">
          Buka <b>Karyawan → Ringkasan</b> orangnya: setiap hari ada rupiahnya dan alasannya (&ldquo;Kenapa begini&rdquo;). Biasanya selisihnya
          ada di satu atau dua hari. Bila aturannya yang berbeda, ubah di Pengaturan, lalu <b>Hitung ulang</b>.
        </QA>
      </>
    ),
  },
  {
    id: "karyawan", title: "Karyawan baru, login HP, karyawan keluar",
    lead: "Data yang dipakai payroll setiap bulan.",
    body: () => (
      <>
        <Steps>
          <li><L href="/dashboard/karyawan">Karyawan</L> → <b>Tambah Karyawan</b> (atau <b>Import Excel</b> untuk banyak orang).</li>
          <li>Isi tanggal masuk, hubungan kerja (PKWTT / PKWT / magang), jenis upah dan gaji pokok, BPJS, shift utama, atasan (SPV).</li>
          <li><b>Login HP</b>: aktifkan di data karyawannya. <b>PIN pertama diserahkan langsung ke karyawannya, jangan lewat WhatsApp.</b>{" "}
            Saat pertama masuk, karyawan wajib mengganti PIN.</li>
          <li>Keluar: isi <b>Tanggal keluar</b>. Hari-hari sesudahnya dalam periode gaji tidak dibayar.</li>
        </Steps>
      </>
    ),
  },
];
