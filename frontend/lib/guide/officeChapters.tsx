// =============================================================================
// === frontend/lib/guide/officeChapters.tsx ===
// G30-2 (10 Des 2026): Panduan for the office (HR, finance, admin). The same text for every company; the
// "Di perusahaan Anda" boxes read the company's own settings (lib/guide/rules.ts). When a feature changes, its
// chapter changes in the same patch.
// G30-3: atasan, finance, pengguna and the settings reference; more FAQ; sub-headings as link targets; the lock
// text now says a locked payroll can be reopened (with a reason, recorded).
// Build check (scripts/check-guide-links.js): every sec("…") must be a <Section title="…"> of Pengaturan payroll,
// and every "Panduan" link elsewhere must point at an id in this file.
// =============================================================================
import { Chapter, Company, Note, Picture, QA, Steps, Sub } from "@/components/guide/Guide";
import type { KasbonRulesJson } from "@/lib/api/kasbon";
import type { PayrollSettings } from "@/lib/api/payroll";
import { kasbonLines, lateLines, mealLines, nightLines, overtimeLines, periodLines } from "@/lib/guide/rules";
import { SETTINGS_GROUPS } from "@/lib/settingsNav";
import Link from "next/link";

export interface OfficeCtx { s: PayrollSettings | null; kasbon: KasbonRulesJson | null; today: string; loading: boolean }

const PAYROLL = "Pengaturan → Pengaturan payroll";
/** "Pengaturan → Pengaturan payroll → <section>": the names must match the page's section titles (build check). */
const sec = (...sections: string[]) => `${PAYROLL} → ${sections.join(", ")}`;
const L = ({ href, children }: { href: string; children: React.ReactNode }) => <Link href={href} style={{ fontWeight: 600 }}>{children}</Link>;
/** undefined while loading, null when the settings could not be read. */
const lines = (ctx: OfficeCtx, f: (s: PayrollSettings) => string[]) => (ctx.s ? f(ctx.s) : ctx.loading ? undefined : null);
const kasbonBox = (ctx: OfficeCtx) => (ctx.kasbon ? kasbonLines(ctx.kasbon) : ctx.loading ? undefined : null);

/** Pengaturan payroll, section by section. Build check: same titles, same set as the page's <Section title="…">. */
const PAYROLL_SECTIONS: [string, string][] = [
  ["Periode", "Tanggal mulai periode, tanggal gajian, pembagi gaji harian (untuk potongan tidak hadir)."],
  ["Lembur", "PP 35/2021 atau tarif tetap, siapa yang menyetujui, pembulatan menit, lembur minimal, batas saat setujui massal."],
  ["Uang makan & keterlambatan", "Uang makan dan sarapan, denda terlambat per menit dan toleransinya."],
  ["Terlambat lama & pulang cepat", "Potong ½ atau 1 hari, masing-masing dengan tanggal mulai berlaku."],
  ["Lembur sampai lewat tengah malam", "Besoknya masuk jam berapa (atau libur), menurut jam pulangnya."],
  ["Batas pengajuan karyawan", "Berapa hari setelah periode selesai lupa finger dan tugas luar masih bisa diajukan dari HP."],
  ["Jam pulang belum ada", "SeeGaji bertanya ke HR bila jam pulang belum ada dan besoknya ada petunjuk. Seberapa awal tap pagi ditanya."],
  ["Tarif per satuan (kubikasi, trip, jam)", "Tarif per m³ / trip / jam, siapa yang berhak, siapa yang mencatat di HP; «Jadi hari» (mis. 2 trip = 1 hari), tanya alat / kendaraan, tarif sendiri, uang makan per hari kerja, bagi hasil kendaraan (ongkos − solar × %), periode bulan kalender (1–30/31) untuk satu proyek, makan kedua di atas sekian jam, kolom di Daftar gaji, dan tanda tangan di «Cetak rekapan»."],   // G43-1b, G43-2b, G43-3b
  ["Pengajuan kasbon dari HP", "Buka / tutup, siapa yang memutuskan, batas sebulan, batas pengajuan, tanggal potong."],
  ["BPJS Ketenagakerjaan & UMK", "Dasar iuran, JKK, UMK, batas upah JP."],
  ["Hak akhir", "Uang pisah dan usaha mikro / kecil, untuk Hitung hak akhir."],
  ["PPh 21", "PPh 21 di slip atau tidak, dan masa pajaknya."],
  ["Slip gaji", "Tempat dan penanda tangan di slip. Logo, nama dan alamat ada di Profil perusahaan."],
  ["Slip gaji di HP", "Karyawan melihat slipnya sendiri di HP: saat payroll dikunci atau pada tanggal bayar pukul sekian; slip lama boleh ikut atau mulai bulan tertentu. Setiap baris bisa ditekan untuk melihat dasarnya."],   // G42, G49b
];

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
        <p><b>Pengaturan</b> (paling bawah) berisi yang diatur sekali: pengguna kantor, lokasi absen, shift, aturan gaji, cuti
          (daftarnya di bab <a href="#pengaturan">Daftar pengaturan</a>). Perubahan pengaturan berlaku untuk payroll yang masih <i>draft</i>
          setelah <b>Hitung ulang</b>. Payroll yang sudah dikunci tidak ikut berubah.</p>
        <Note>Angka kuning di menu (mis. di <b>Payroll</b>) = ada yang menunggu Anda, misalnya pengajuan kasbon dari HP.
          Tombol <b>Panduan</b> di judul halaman membuka bab panduan untuk halaman itu.</Note>
        {/* G32-1 */}
        <p><b>Perlu ruang lebih lebar?</b> Klik tombol kuning di tepi menu untuk menciutkannya jadi ikon saja; klik lagi untuk
          membukanya. Arahkan mouse ke ikon untuk melihat namanya. Titik kuning di ikon = ada yang menunggu Anda.</p>
      </>
    ),
  },
  {
    id: "bulanan", title: "Siklus bulanan HR (sebelum gajian)",
    lead: "Urutan kerja dari data absen sampai slip gaji. Ikuti dari atas; yang tidak diubah mengikuti aturan perusahaan.",
    body: (ctx) => (
      <>
        <Company lines={lines(ctx, periodLines)} where={sec("Periode")} />
        {/* G55 */}
        <Sub id="ringkasan-periode">Ringkasan: mulai dari sini</Sub>
        <p><L href="/dashboard">Ringkasan</L> menyesuaikan diri dengan cara absen. SeeGaji melihatnya dari data absennya sendiri:</p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.6 }}>
          <li><b>Absen lewat file mesin</b>: Ringkasan menampilkan <b>periode gaji</b>, bukan hari ini. Selama file belum diimport, tidak
            ada yang disebut tidak hadir. Setelah diimport, semua yang janggal di seluruh periode langsung tampil, dan setiap baris
            membuka langkahnya di Perlu Tinjau.</li>
          <li><b>Absen lewat HP</b>: Ringkasan menampilkan hari ini, karena tap langsung masuk.</li>
          <li><b>Keduanya</b>: periode gaji di atas, lalu <b>Hari ini</b> hanya untuk yang absen lewat HP.</li>
        </ul>
        <p>Periode yang payroll-nya belum dikunci tampil paling atas. Payroll lama yang masih Draft disebut satu baris di bawahnya. <b>Siap dihitung</b> hanya muncul kalau datanya lengkap sampai
          akhir periode dan tidak ada yang menunggu keputusan.</p>
        <Note><b>Belum ada data</b> di halaman Absensi berarti file mesin belum sampai ke tanggal itu. Itu bukan tidak hadir.</Note>
        <Sub id="file-mesin">1. Data absen masuk</Sub>
        <Steps>
          <li>Buka <L href="/dashboard/absensi/tinjau">Perlu Tinjau</L> → langkah <b>File mesin</b> → <b>Import file mesin</b>.
            Disarankan dua kali sebulan, supaya pekerjaan akhir bulan tidak menumpuk.</li>
          <li>Karyawan <b>tanpa shift</b>: tap sore diikuti tap pagi besoknya bisa berarti kerja malam, atau ada tap yang terlupa.
            SeeGaji menunjukkannya di pratinjau. Pilih satu hari atau dua hari di <b>Pengaturan → Shift</b>. Lebih pasti
            lagi kalau setiap karyawan punya shift.</li>
          <li>File yang bisa dibaca: Excel (.xls, .xlsx), attlog.dat, CSV, atau <b>PDF dari program mesin</b> (laporan
            «Data Transaksi»). PDF hasil scan atau foto ditolak, karena jamnya bisa salah terbaca.</li>
          <li>Karyawan yang absen lewat HP tidak perlu di-import: tap-nya langsung masuk.</li>
        </Steps>
        <Sub id="catatan-hr">2. Catatan dari buku (bila banyak)</Sub>
        <Steps>
          <li>Buka <L href="/dashboard/absensi/catatan-hr">Catatan HR</L> → unduh template Excel.</li>
          <li>Satu baris per hari: tanggal, no. karyawan, <b>apa yang terjadi</b> (pilih dari daftar), jam bila perlu, lembur, alasan.</li>
          <li>Unggah → periksa <b>Pratinjau</b> (rupiah sebelum dan sesudah per orang) → <b>Simpan</b>.</li>
        </Steps>
        <Picture of="Catatan HR: pratinjau sebelum disimpan" />
        <Sub id="hari-libur">Hari libur: pilih sekali setahun</Sub>
        <p>Libur nasional dan cuti bersama dari pemerintah sudah ada di <L href="/dashboard/hari-libur">Pengaturan → Hari libur</L>.
          SeeGaji tidak menebak; HR yang memilih:</p>
        <Steps>
          <li>Pilih tahunnya, lalu <b>Libur</b> atau <b>Masuk</b> per hari. Untuk sebagian lokasi atau karyawan, buka <b>Berlaku untuk</b>.</li>
          <li><b>Simpan</b>. Payroll yang masih draft langsung dihitung ulang; yang sudah dikunci tidak berubah.</li>
          <li>Libur yang bukan dari pemerintah (mis. HUT perusahaan): <b>Libur perusahaan sendiri</b>.</li>
        </Steps>
        <p>Di hari libur tidak ada yang tercatat tidak hadir dan cuti tidak berkurang. Yang tetap masuk dihitung lembur hari libur, sesuai
          aturan lembur orangnya. Di Rekap periode, kolom tanggalnya biru.</p>
        <Note>Ada libur nasional yang terlewat? SeeGaji mengingatkan di Ringkasan, Perlu Tinjau, dan di payroll sebelum dikunci.
          Pilih <b>Jadikan libur</b> atau <b>Memang masuk kerja</b>.</Note>
        <Note>Dibayar <b>per pekerjaan</b> (supir cadangan, operator) dan tidak punya jadwal tetap? Kosongkan <b>Shift utama</b> di datanya.
          Hari tanpa tap lalu tampil <b>PK</b>, bukan tidak hadir, karena upahnya dari catatan Produksi. Kalau ada tap, tetap tercatat Hadir.</Note>
        <Sub id="siap-gajian">3. Siap gajian? (Perlu Tinjau)</Sub>
        <p>Halaman ini menuntun langkah demi langkah dengan bilah kemajuan &ldquo;x dari y langkah beres&rdquo;:</p>
        <Steps>
          <li><b>Ada kejadian?</b> (mati listrik, mesin rusak) dan <b>Tidak perlu absen / sudah keluar?</b>: tandai orang atau hari yang tidak wajib absen.</li>
          <li><b>Lembur</b>: putuskan dibayar atau tidak, dan berapa jam (atau ambil dari file rekap).</li>
          <li><b>Lupa tap</b> dan <b>Terlambat &amp; pulang cepat</b>: buka orangnya, centang harinya, lalu pilih{" "}
            <b>Potong sesuai aturan</b> (memang dipotong), <b>Maafkan</b> (ada alasan), atau <b>Tugas luar</b> (dihitung hadir penuh).
            Bila banyak hari, pakai <b>Catatan HR</b>.</li>
          <li><b>Tidak cocok</b>: dua hal yang tidak mungkin sama-sama benar (mis. masuk padahal cuti). Perbaiki, atau pilih <b>Sudah benar</b>.</li>
          <li><b>Saran SeeGaji</b>: misalnya tap 02:00 atau 06:54 yang sebenarnya jam pulang malam sebelumnya, atau jam pulang yang belum ada padahal besoknya datang siang. HR yang memutuskan.</li>
        </Steps>
        <Note>Setiap tombol massal punya <b>Urungkan</b>, dan semua perubahan tercatat (siapa, kapan, apa).</Note>
        <Sub id="payroll">4. Payroll</Sub>
        <Steps>
          <li><L href="/dashboard/payroll">Payroll</L> → pilih bulan → <b>Buat &amp; hitung</b>.</li>
          <li><b>Item manual</b>: insentif, kubikasi yang dari nota, potongan lain. Kolomnya dibagi ke tab <b>Penghasilan</b>,{" "}
            <b>Potongan</b> dan <b>Dari Produksi</b> (hanya dilihat); <b>Simpan</b> menyimpan semua tab. Kolom baru: <b>+ Kolom</b>.{" "}
            THR yang sudah ditransfer sebelum gajian: biarkan di Penghasilan (tetap dihitung untuk pajak), lalu buat kolom Potongan,
            mis. «THR sudah dibayar», dengan jumlah yang sama supaya tidak ditransfer dua kali.</li>
          <li>Karyawan yang dibayar per trip / jam / hari (mis. supir cadangan, operator): catat setiap hari di{" "}
            <L href="/dashboard/produksi">Produksi</L> → <b>Per karyawan</b>. Payroll menghitung sendiri; <b>Cetak rekapan</b>{" "}
            dan <b>Unduh Excel</b> untuk arsip (kotak tanda tangan, mis. «Diperiksa oleh», diatur di Pengaturan payroll →{" "}
            Tarif per satuan). Supir bagi hasil: catat trip per rute dan <b>Isi solar</b> di tempat yang sama.
            Banyak catatan sekaligus? Lihat <a href="#isi-sekaligus">Isi sekaligus</a> di bawah.</li>
          <li>Setelah absensi atau pengaturan diubah: <b>Hitung ulang</b>. Item yang diketik tetap aman.</li>
          <li>Periksa tanda ⚠ (peringatan) dan beberapa slip. Daftar gaji Excel: <L href="/dashboard/laporan">Laporan</L>.</li>
          <li><b>Kunci payroll</b> bila sudah benar: absensi periode itu ikut dikunci dan angkanya tidak berubah lagi.
            Lanjutannya (transfer, slip, laporan) di bab <a href="#finance">Untuk finance</a>.</li>
        </Steps>
        <Picture of="Payroll: daftar slip dan tombol Hitung ulang" />
        {/* G45-2b */}
        <Sub id="isi-sekaligus">Isi sekaligus: trip, jam, solar dan komponen gaji satu periode</Sub>
        <p>Buka <L href="/dashboard/produksi">Produksi</L> → <b>Isi sekaligus</b>, pilih bulannya, lalu salah satu:</p>
        <Steps>
          <li><b>Isi di tabel</b>: satu baris per pekerjaan per tanggal, bisa untuk beberapa orang. Bisa ditempel dari Excel.</li>
          <li><b>Upload Excel</b>: unduh templatenya, isi, unggah. Nama, jenis, rute dan kendaraan dipilih dari daftar.</li>
          <li>Periksa <b>Pratinjau</b>: hitungan setiap orang sebelum dan sesudah. Lalu <b>Simpan</b>.</li>
        </Steps>
        <ul style={{ paddingLeft: 20, lineHeight: 1.65 }}>
          <li>Baris yang sama tidak dicatat dua kali, jadi file yang sama aman diunggah lagi.</li>
          <li><b>Berubah</b> = SeeGaji sudah punya catatan lain di hari itu. Pilih <b>Ganti</b> (membetulkan) atau <b>Tambah</b>{" "}
            (pekerjaan kedua). Tanpa pilihan, baris itu dilewati.</li>
          <li>Baris yang salah dilewati dan bisa diunduh untuk diperbaiki; baris lain tetap tersimpan.</li>
          <li><b>Komponen gaji</b> = tambahan atau potongan sebulan dalam rupiah; payroll bulan itu harus sudah dibuat. Kasbon tetap
            di <L href="/dashboard/payroll/pinjaman">Pinjaman &amp; kasbon</L>.</li>
          <li>Salah simpan? <b>Urungkan</b> di Riwayat, selama payroll belum dikunci dan catatannya belum diubah lagi.</li>
        </ul>
        {/* G48b */}
        <p><b>Satu proyek dihitung tanggal 1 s/d akhir bulan?</b> Buat tarif sendiri untuk proyek itu (Pengaturan payroll → Tarif per satuan)
          dengan Periode <b>Bulan kalender</b>, dan centang operatornya. Payroll Desember lalu membayar pekerjaan 1–31 Des untuk tarif itu;
          tarif lain tetap ikut periode payroll. Payroll mengingatkan bila bulannya belum selesai saat dikunci. Terlanjur dicatat di tarif lain?
          Produksi → Per karyawan → <b>Pindahkan catatan</b>.</p>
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
          <li><b>Tidak masuk / pulang: sakit, izin, cuti</b>: pilih jenisnya, 1 hari atau ½ hari. <b>UL</b> = <b>Izin tanpa upah (UL)</b>. Sakit: ada surat dokter atau tidak.</li>
          <li><b>Salah tap / bukan dia</b>: tap itu diabaikan.</li>
        </ul>
        {/* G33-3 */}
        <Note><b>½ hari dari HP:</b> karyawan bisa mengajukan ½ hari cuti tahunan atau izin tanpa upah di HP; atasan atau HR
          (<L href="/dashboard/cuti">Cuti &amp; Izin</L>) memutuskan. Setelah disetujui, harinya otomatis ½ hari, dan lembur di
          hari itu tetap Anda putuskan. Tidak ada tap sama sekali? Setengah hari lainnya juga dipotong.</Note>
        <p>Sebelum <b>Simpan</b>, kotak <b>Akibatnya</b> menunjukkan rupiah sebelum → sesudah. Lembur tetap bisa diputuskan di kotak yang sama.</p>
        <Picture of="Kotak “Apa yang terjadi hari ini?” dengan Akibatnya" />
      </>
    ),
  },
  {
    id: "cuti-tahunan", title: "Jatah cuti tahunan dan saldo awal",                                   // G36-1
    lead: "12 hari sekaligus atau 1 hari setiap bulan, kapan sisanya hangus, dan sisa cuti saat aturan mulai.",
    body: () => (
      <>
        <Steps>
          <li>Buka <L href="/dashboard/cuti/pengaturan">Pengaturan cuti</L> → <b>Jatah cuti tahunan</b>. Pilih cara memberikan
            cuti, sampai kapan sisanya berlaku, dan mulai kapan. Klik <b>Simpan aturan cuti</b>.</li>
          <li>Isi <b>Saldo awal</b>: sisa cuti setiap orang pada hari sebelum aturan mulai. Bisa ditempel dari Excel. Semua mulai
            dari nol? Pilih <b>Mulai dari 0 untuk semua</b> di aturan cuti, maka saldo awal tidak perlu diisi. Sisa lama
            langsung 0 sejak aturan itu disimpan. Slip yang dibayar sesudah aturan mulai juga menulis sisa cuti 0.</li>
          <li>Lihat sisa cuti semua karyawan di <b>Cuti &amp; Izin → Sisa cuti</b>. Klik nama untuk melihat dari mana
            angkanya (+ hari yang masuk, − cuti yang dipakai, − yang hangus). <b>Unduh Excel</b> untuk arsip HR.</li>
          <li>Selesai. Sesudah itu SeeGaji menghitung sendiri; karyawan melihat sisanya di HP.</li>
        </Steps>
        <ul style={{ paddingLeft: 20, lineHeight: 1.65 }}>
          <li>Cuti yang paling dulu hangus selalu dipakai paling dulu.</li>
          <li><b>Awal periode gaji</b>: cuti bertambah 1 hari setiap tanggal awal periode gaji (misalnya tanggal 26). Hari tanggal
            26 Desember masuk ke cuti tahun berikutnya, karena periode gajinya Januari.</li>
          <li>Karyawan baru mendapat 12 hari setelah 12 bulan bekerja, lalu mengikuti aturan perusahaan. Atau pilih <b>Setelah
            12 bulan: 1 hari setiap bulan</b>; ini di bawah batas UU, jadi harus tertulis di Peraturan Perusahaan.</li>
          <li>Cuti untuk bulan depan boleh diajukan memakai hari yang baru masuk sebelum tanggal cutinya.</li>
          <li>Saldo awal yang belum diisi bukan 0 dan bukan 12: orang itu belum bisa mengajukan cuti tahunan.</li>
          <li>Aturan berganti di tahun lain? Pilih 1 Januari tahun itu. Cuti tahun sebelumnya tetap memakai aturan lama.</li>
        </ul>
        <Note>Tulis juga aturannya di Peraturan Perusahaan atau perjanjian kerja (UU No. 27/2026 Pasal 118 ayat 7).</Note>
      </>
    ),
  },
  {
    id: "atasan", title: "Atasan (SPV) dan persetujuan di HP",
    lead: "Sebagian keputusan harian dibuat atasan di HP-nya. HR yang mengatur siapa atasan siapa.",
    body: () => (
      <>
        <Steps>
          <li><L href="/dashboard/karyawan">Karyawan</L> → centang orang-orangnya → pilih atasannya → <b>Atur atasan</b>.
            Bisa juga <b>Tanpa atasan (langsung ke HR)</b>.</li>
          <li>Atasan memakai HP-nya sendiri, dengan login karyawan biasa (nomor HP dan PIN). Jadi atasan juga perlu <b>Login HP</b>.</li>
        </Steps>
        <p>Yang diputuskan atasan di HP:</p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.65 }}>
          <li><b>Lembur</b>: membuat rencana lembur (tim klik &ldquo;Ikut lembur&rdquo;), menyetujui atau menolak, mencatat lembur dari log,
            dan <b>Verifikasi lembur</b> (jam yang dibayar; jam yang dikurangi wajib diberi alasan).</li>
          <li><b>Tugas luar (DL)</b> dari timnya: disetujui = hari itu dihitung hadir penuh, tanpa denda terlambat.</li>
          <li><b>Lupa finger</b> dan <b>Izin terlambat</b>.</li>
          <li><b>Cuti &amp; izin</b> timnya.</li>
          <li><b>Kasbon</b>, bila pengaturan kasbon memakai &ldquo;atasan dulu, lalu HR&rdquo;. Disetujui atasan = diteruskan ke HR.</li>
        </ul>
        <Note>Karyawan yang <b>belum punya atasan</b> di SeeGaji belum bisa mengajukan lupa finger dan izin terlambat dari HP.
          Atur atasannya dulu.</Note>
      </>
    ),
  },
  {
    id: "kasbon", title: "Kasbon dari HP (HR & finance)",
    lead: "Karyawan mengajukan di HP; HR / finance memutuskan jumlahnya; dipotong setelah uangnya diserahkan.",
    body: (ctx) => (
      <>
        <Company lines={kasbonBox(ctx)} where={sec("Pengajuan kasbon dari HP")} />
        <Steps>
          <li>Pengajuan baru: angka kuning di <b>Payroll</b>. Buka <L href="/dashboard/payroll/pinjaman">Payroll → Pinjaman &amp; kasbon</L>.</li>
          <li>Di setiap pengajuan terlihat gaji bersih orang itu di payroll draft bulan itu, dan tanda merah bila melebihi batas.</li>
          <li><b>Setujui &amp; cairkan</b>: isi <b>Jumlah disetujui</b> (boleh lebih kecil dari yang diajukan, tidak boleh lebih besar),
            tanggal uang diserahkan, tunai / transfer. Kasbon langsung masuk payroll draft bulan potongnya.</li>
          <li><b>Setujui saja</b>: uangnya diserahkan nanti; klik <b>Cairkan</b> saat itu. Sebelum dicairkan, tidak ada yang dipotong.</li>
          <li><b>Tolak</b>: tulis alasannya; karyawan membacanya di HP.</li>
          <li><b>Untuk finance</b>: klik <b>Unduh Excel</b>, pilih periode. Isinya yang disetujui / dicairkan di periode itu
            (dan yang dicatat HR), dengan kolom tanda tangan. Tanpa gaji, NIK, atau nomor rekening.</li>
          <li><b>Pindah dari buku Excel</b>: klik <b>Upload buku pinjaman</b> dan pilih buku pinjaman HR apa adanya (atau
            <b> Unduh template SeeGaji</b>). Jawab «Gaji bulan itu sudah ditransfer?»: <b>Belum</b> (sisa lama, kasbon dan
            potongan bulan itu masuk payroll bulan itu) atau <b>Sudah</b> (hanya sisanya, mulai bulan berikutnya). Periksa
            pratinjau: <b>Akan dibuat</b> / <b>Akan diubah</b> disimpan; <b>Perlu keputusan HR</b>, <b>Pilih karyawan</b> dan
            <b> Isi potongan / bulan</b> menunggu Anda (klik «Kenapa?» untuk angkanya). Cocokkan totalnya dengan Excel,
            lalu <b>Simpan</b>. Upload yang sama dua kali tidak menggandakan apa pun, dan
            upload terakhir bisa <b>Diurungkan</b> selama payroll-nya belum dikunci. Kolom yang tidak dikenal dipilih
            sekali di <b>Pilih kolom</b>; gaji, rekening dan NIK tidak pernah dibaca.</li>
        </Steps>
        <Note>Pinjaman cicilan (jumlah besar) dicatat HR sendiri: <b>Pinjaman &amp; kasbon → Pinjaman baru</b>.
          Payroll memotong cicilannya setiap bulan dan slip menampilkan sisa pinjaman.</Note>
      </>
    ),
  },
  {
    id: "finance", title: "Untuk finance: periksa, kunci, bayar",
    lead: "Dari payroll draft sampai gaji ditransfer dan slip dibagikan.",
    body: () => (
      <>
        <Steps>
          <li>Buka <L href="/dashboard/payroll">Payroll</L> → bulannya. Kartu di atas: <b>Total bruto</b>, <b>Total potongan</b>,{" "}
            <b>Total ditransfer</b>, dan <b>Ditanggung perusahaan</b> (BPJS, PPh 21).</li>
          <li>Periksa per orang: <b>Daftar gaji (Excel)</b> atau <b>Lihat daftar gaji</b>, tanda ⚠, dan catatan di slip.
            Ada yang janggal? Rincian per hari ada di <b>Karyawan → Ringkasan</b> orangnya.</li>
          <li>Kasbon yang menunggu: jumlahnya diputuskan di <a href="#kasbon">Pinjaman &amp; kasbon</a>.</li>
          <li>Sudah benar: <b>Kunci payroll</b>.</li>
          <li><b>File transfer bank</b> (muncul setelah dikunci): file CSV berisi bank, no. rekening dan jumlah per orang.
            Karyawan yang belum bisa ditransfer (mis. rekening belum diisi) disebutkan dulu dan tidak masuk file.</li>
          <li><b>Slip gaji</b>: cetak semua slip sekaligus, atau satu slip dari rincian orangnya (<b>Cetak slip ini</b>).</li>
          <li><b>Slip di HP</b> (bila aktif di Pengaturan payroll): setelah dikunci, setiap karyawan dengan login HP melihat
            slipnya sendiri. Kotak «Slip di HP» di halaman payroll menunjukkan sejak kapan dan berapa orang sudah membuka.</li>
          <li><b>Slip di HP menjelaskan dirinya sendiri</b>: karyawan menekan satu baris dan melihat tanggal, jam, hitungan, dan tanggal yang tidak
            dihitung beserta alasannya. Rinciannya disimpan saat Anda klik <b>Kunci payroll</b>; buka kunci lalu kunci lagi = dibuat ulang. Catatan HR
            tidak pernah tampil. Total yang Anda ketik sendiri tampil sebagai «Jumlah ini diisi HR».</li>
          <li><L href="/dashboard/laporan">Laporan</L> → <b>BPJS &amp; PPh 21</b>: iuran BPJS Ketenagakerjaan dan PPh 21 per karyawan
            yang disetor untuk payroll itu (bisa diunduh Excel).</li>
        </Steps>
        <Sub id="kolom-laporan">Laporan: susun kolom daftar gaji sendiri</Sub>
        <Steps>
          <li><L href="/dashboard/laporan">Laporan</L> → <b>Daftar gaji</b> → <b>Atur kolom</b>. Mulai dari <b>Buku gaji lengkap</b> atau <b>Standar SeeGaji</b>.</li>
          <li>Centang kolomnya, geser urutannya, dan ganti namanya bila perlu (mis. &ldquo;Lembur 12.5k/jam&rdquo;).</li>
          <li>Beri nama, mis. <b>Buku gaji HR</b>, lalu <b>Simpan tampilan</b>. Bulan depan tinggal dipilih. Excel mengikuti tampilan yang sama.</li>
        </Steps>
        <p>Item yang dicatat terpisah (mis. Kubikasi TM, Kubikasi CP, Bongkar Semen) bisa punya kolom sendiri. Hitungan payroll dan slip tidak berubah.</p>
        <Note>NIK, NPWP dan rekening disamarkan di layar, tetapi tertulis lengkap di Excel. Unduhannya tercatat di Riwayat perubahan.</Note>
        <Note>File transfer berisi nomor rekening: simpan di komputer kantor, jangan dikirim lewat WhatsApp.</Note>
        <Sub id="buka-kunci">Ternyata ada yang salah setelah dikunci?</Sub>
        <Steps>
          <li><b>Buka kunci</b> → tulis alasannya (wajib; tercatat dengan nama Anda).</li>
          <li>Perbaiki → <b>Hitung ulang</b> → periksa orang yang berubah → <b>Kunci payroll</b> lagi.</li>
          <li>Bila file transfer atau slip sudah dipakai, buat ulang dan bandingkan jumlahnya untuk orang yang berubah.</li>
        </Steps>
      </>
    ),
  },
  {
    id: "kenapa", title: "Kenapa angkanya begini?",
    lead: "Pertanyaan yang paling sering, dijawab dengan aturan perusahaan Anda sendiri.",
    body: (ctx) => (
      <>
        <QA q="Kenapa dipotong per menit, atau ½ / 1 hari?">
          <Company lines={lines(ctx, (s) => lateLines(s, ctx.today))} where={sec("Uang makan & keterlambatan", "Terlambat lama & pulang cepat")} />
          Tidak mau dipotong untuk hari tertentu? Di Perlu Tinjau pilih <b>Maafkan</b> atau <b>Tugas luar</b>, atau di kotak hari pilih alasannya.
          Potongan ½ hari juga bisa karena izin atau sakit ½ hari yang dicatat HR.
        </QA>
        <QA q="Kenapa uang makan dapat / tidak dapat?">
          <Company lines={lines(ctx, mealLines)} where={sec("Uang makan & keterlambatan")} />
        </QA>
        <QA q="Makannya sudah dibayar supervisor atau customer. Uang makannya bagaimana?">
          Buka harinya (Karyawan → Ringkasan, atau klik harinya di Absensi) → kotak <b>Uang makan</b> → <b>Ubah uang makan</b>. Pilih <b>Tidak ada uang
          makan</b> dan siapa yang menanggung, atau <b>Ditentukan HR</b> dan isi berapa kali. Satu tim? <b>Terapkan juga ke…</b>, lalu centang orangnya.
          Keputusan HR menang atas aturan, payroll draft langsung ikut, dan semuanya tercatat di Riwayat perubahan. Salah pilih: <b>Kembali ke aturan</b>.
        </QA>
        <QA q="Bagaimana lembur dihitung?">
          <Company lines={lines(ctx, overtimeLines)} where={sec("Lembur")} />
        </QA>
        <QA q="Lembur sampai lewat tengah malam: besoknya masuk jam berapa?">
          <Company lines={lines(ctx, nightLines)} where={sec("Lembur sampai lewat tengah malam")} />
        </QA>
        <QA q="Kasbon sudah disetujui, tapi belum terpotong?">
          Kasbon baru dipotong setelah <b>Dicairkan</b> (uangnya diserahkan). Lihat statusnya di <b>Pinjaman &amp; kasbon</b>.
          Sudah dicairkan? Kasbon masuk payroll bulan potongnya (lihat kotak kuning di bab <a href="#kasbon">Kasbon</a>);
          bisa jadi itu payroll bulan berikutnya.
        </QA>
        <QA q="Karyawan tidak bisa mengajukan lupa finger atau izin terlambat di HP?">
          Ia belum punya atasan di SeeGaji. <b>Karyawan</b> → centang orangnya → <b>Atur atasan</b> (bab <a href="#atasan">Atasan</a>).
        </QA>
        <QA q="Karyawan lupa PIN?">
          <b>Karyawan</b> → orangnya → <b>Login HP karyawan</b> → <b>Atur ulang PIN</b>. Serahkan PIN baru langsung ke orangnya, jangan lewat WhatsApp.
          Emailnya sudah diisi? <b>Kirim PIN ke email</b> (berlaku 72 jam).
          Saat masuk, ia wajib membuat PIN sendiri.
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
          <li>Daftarnya menampilkan karyawan <b>aktif</b>. Sehari setelah Tanggal keluar, orangnya pindah ke <b>Sudah keluar</b>.
            Datanya tetap ada untuk slip dan pajak, dan tetap ketemu lewat pencarian.</li>
          <li>Isi tanggal masuk, hubungan kerja (PKWTT / PKWT / magang), jenis upah dan gaji pokok, BPJS, shift utama, atasan (SPV).</li>
          <li><b>Login HP</b>: aktifkan di data karyawannya (banyak orang sekaligus: centang → <b>Aktifkan HP</b>).{" "}
            <b>PIN pertama diserahkan langsung ke karyawannya, jangan lewat WhatsApp.</b>{" "}
            Saat pertama masuk, karyawan wajib mengganti PIN.</li>
          <li>Karyawan punya email? Isi <b>Email</b> di datanya, simpan, lalu <b>Kirim PIN ke email</b>: PIN sementara
            langsung ke emailnya (HR tidak melihat PIN-nya), berlaku 72 jam. Tidak dipakai dalam 72 jam? Kirim lagi.</li>
          <li>Keluar: isi <b>Tanggal keluar</b>. Hari-hari sesudahnya dalam periode gaji tidak dibayar.</li>
        </Steps>
      </>
    ),
  },
  {                                                                                              // G43-3b
    id: "kontrak", title: "Kontrak dan masa percobaan",
    lead: "SeeGaji mengingatkan; HR yang memutuskan. Tidak ada yang berubah sendiri.",
    body: () => (
      <>
        <Steps>
          <li><L href="/dashboard/pengingat-kontrak">Pengaturan → Pengingat kontrak</L> → centang <b>Ingatkan HR</b>, atur berapa hari
            sebelumnya (bawaan: kontrak 30 hari, masa percobaan 14 hari), email ringkasan (bawaan: Senin 07.00) dan siapa
            penerimanya → <b>Simpan</b>.</li>
          <li><L href="/dashboard/karyawan">Karyawan</L>: untuk PKWT isi <b>Kontrak sampai</b>; untuk karyawan baru tetap isi{" "}
            <b>Masa percobaan sampai</b>. Banyak orang sekaligus: kolom <b>Kontrak Sampai (PKWT)</b> di Import Excel.</li>
          <li>Ringkasan menampilkan <b>Kontrak &amp; masa percobaan · perlu diputuskan</b>: merah = sudah lewat dan belum
            diputuskan, kuning = kontrak segera habis, biru = masa percobaan segera selesai.</li>
          <li><b>Perpanjang</b>: kontrak berikutnya mulai sehari setelah kontrak sekarang habis (pilih 6 bulan, 1 tahun atau
            2 tahun, atau tanggal sendiri) dan boleh diberi no. surat. <b>Jadikan tetap</b>: PKWTT mulai tanggal yang dipilih.{" "}
            <b>Tidak diperpanjang</b>: mengisi Tanggal keluar, lalu lanjut ke <b>Hak akhir karyawan</b> (uang kompensasi,
            alasan «Kontrak (PKWT) berakhir»).</li>
          <li>Masa percobaan: <b>Lolos</b>, atau <b>Tidak lolos</b> dengan hari terakhir bekerja.</li>
          <li>Salah pilih? Di data karyawannya, <b>Batalkan</b> langkah terakhir (sampai 30 hari, selama datanya belum diubah lagi).</li>
        </Steps>
        <Note>Peringatan aturan di data karyawan (tidak menghalangi simpan): PKWT tidak boleh memakai masa percobaan
          (UU 13/2003 Pasal 58); masa percobaan paling lama 3 bulan (Pasal 60); total PKWT paling lama 5 tahun
          (PP 35/2021 Pasal 8). Staf HR melihat daftarnya bila «Detail karyawan» dibuka, tetapi keputusan hanya HR.</Note>
      </>
    ),
  },
  {
    id: "pengguna", title: "Pengguna kantor dan keamanan",
    lead: "Setiap orang kantor punya login sendiri, jadi setiap perubahan tercatat atas namanya.",
    body: () => (
      <>
        <Steps>
          <li><L href="/dashboard/pengguna">Pengaturan → Pengguna</L> (hanya Pemilik dan Admin) → isi nama, email, peran →{" "}
            <b>Kirim undangan</b>. Orangnya menerima email, membuat password sendiri (tautan sekali pakai, 72 jam), lalu login
            dengan emailnya. Belum masuk? <b>Kirim ulang</b>; salah orang? <b>Batalkan</b>.</li>
          <li>Peran: <b>Pemilik</b>, <b>Admin</b> dan <b>HR</b> bisa memakai semua halaman kantor; Pemilik dan Admin juga mengatur pengguna.
            Satu perusahaan punya satu Pemilik; ia bisa <b>menyerahkan pemilik</b> kepada Admin yang aktif.</li>
          <li><b>Staf HR (tanpa uang)</b>: Absensi (harian, rekap, import mesin, log kehadiran), Perlu Tinjau, Catatan HR,
            Kejadian, Lembur &amp; SPL (jam saja), Cuti &amp; Izin, Karyawan tanpa gaji, Ringkasan (lembur dalam jam) dan
            Produksi (jumlah saja). <b>Hanya melihat</b>: Lokasi, Shift dan Pengaturan cuti. Itu peran bawaan «Staf HR
            (tanpa uang)»; Pemilik atau Admin bisa mengubahnya per bagian (Tidak / Lihat / Ubah) atau membuat peran lain di
            <b>Pengaturan → Akses pengguna</b>, lalu memilih peran setiap orang di Pengguna. Ia memutuskan hari orang lain
            (potong, maafkan, lembur) dengan menit dan hari, <b>tanpa rupiah</b>: angka rupiah memang tidak dikirim kepadanya.
            Tidak melihat gaji, upah, rekening, BPJS, pajak, kasbon maupun payroll. Saat mengundang, pilih <b>data karyawan
            orang ini</b>: hari, lembur, dan pengajuannya sendiri tetap diputuskan HR (juga bila ada di file import). Karyawan baru dari Staf HR bertanda{" "}
            <b>Upah belum diisi</b> sampai HR mengisinya. PIN hanya bisa dikirim ke email; slip PIN dan email karyawan diurus HR.</li>
          <li>Tidak punya email? <b>Buat password sementara</b>: <b>serahkan langsung, jangan lewat WhatsApp.</b> Saat pertama masuk, wajib diganti.</li>
          <li><b>Ubah</b> memperbaiki nama dan No. HP. <b>Ganti email</b>: SeeGaji mengirim tautan ke email baru; email login
            berganti setelah orangnya menekan tautan itu (sampai saat itu email lama tetap dipakai), dan email lama menerima
            pemberitahuan. Salah ketik email undangan? <b>Ganti email</b> mengirim undangan baru ke alamat yang benar.
            Email sendiri: <b>Akun saya → Email login</b>.</li>
          <li>Lupa password: Pemilik / Admin memakai <b>reset password</b> di Pengguna. Ganti sendiri: <b>Akun saya · ubah password</b> (kiri bawah).</li>
          <li>Orang kantor yang keluar: <b>nonaktifkan</b> di Pengguna, hari itu juga.</li>
        </Steps>
        {/* G45-3b */}
        <Sub id="riwayat-perubahan">Siapa yang mengubah?</Sub>
        <p><L href="/dashboard/riwayat">Pengaturan → Riwayat perubahan</L> mencatat setiap perubahan dengan nama, jam dan <b>peran saat
          itu</b> (HR, Staf HR, atasan). Pilih per peran, orang, bagian atau tanggal; bisa diunduh ke Excel. Naik jabatan kemudian tidak
          mengubah riwayat lama. Hanya HR, Admin dan Pemilik yang membukanya, karena ada angka gaji. Perubahan lama
          tampil tanpa peran bila perannya tidak diketahui pasti.</p>
        <Note>Jangan memakai satu login bersama. Riwayat perubahan (siapa, kapan, apa) hanya berguna bila setiap orang masuk dengan loginnya sendiri.</Note>
      </>
    ),
  },
  {
    id: "pengaturan", title: "Daftar pengaturan",
    lead: "Semua yang diatur sekali, dan di mana mengubahnya.",
    body: () => (
      <>
        {SETTINGS_GROUPS.filter((g) => !g.cards.some((c) => c.href === "/dashboard/panduan")).map((g) => (
          <div key={g.title} style={{ breakInside: "avoid" }}>
            <h3 style={{ fontSize: 16, margin: "14px 0 4px" }}>{g.title}</h3>
            <ul style={{ paddingLeft: 20, lineHeight: 1.65, margin: "4px 0 10px" }}>
              {g.cards.map((c) => (
                <li key={c.href}><L href={c.href}>{c.title}</L>{c.managersOnly ? " (Pemilik / Admin)" : ""}: {c.hint}</li>
              ))}
            </ul>
          </div>
        ))}
        {/* G33-1 */}
        <Sub id="profil-perusahaan">Logo, nama dan alamat perusahaan</Sub>
        <Steps>
          <li>Buka <L href="/dashboard/profil-perusahaan">Profil perusahaan</L> (Pemilik / Admin).</li>
          <li><b>Pilih logo</b>: gambar PNG atau JPG. PNG dengan latar transparan paling rapi. Logo langsung tersimpan.</li>
          <li>Isi nama, alamat dan telepon, lihat contoh kepala slip di bawahnya, lalu <b>Simpan</b>.</li>
        </Steps>
        <Note>Slip selalu dicetak dengan logo, nama dan alamat yang sekarang, juga untuk payroll yang sudah dikunci.
          Angka rupiahnya tidak berubah.</Note>
        <Sub id="pengaturan-payroll">Isi Pengaturan payroll</Sub>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13.5, margin: "6px 0 12px" }}>
          <tbody>
            {PAYROLL_SECTIONS.map(([title, what]) => (
              <tr key={title} style={{ borderTop: "1px solid var(--line)", breakInside: "avoid" }}>
                <td style={{ padding: "6px 10px 6px 0", fontWeight: 700, verticalAlign: "top", width: "34%" }}>{title}</td>
                <td style={{ padding: "6px 0", verticalAlign: "top" }}>{what}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <Note>Perubahan berlaku untuk payroll draft setelah <b>Hitung ulang</b>; payroll yang dikunci tidak berubah.
          Aturan terlambat lama memakai <b>tanggal mulai</b>: hari-hari sebelum tanggal itu tetap memakai aturan lama.</Note>
      </>
    ),
  },
];
