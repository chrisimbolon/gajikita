// =============================================================================
// === frontend/lib/settingsNav.ts ===
// G30-1 (10 Des 2026): everything a company sets up once, in one place (the sidebar's "Pengaturan" and the hub
// page /dashboard/pengaturan). The pages keep their own URLs, so bookmarks and in-page links still work; the
// sidebar keeps "Pengaturan" highlighted on any of them. New settings pages: add a row here, nothing else.
// =============================================================================
export interface SettingsCard {
  href: string;
  title: string;
  hint: string;
  icon: "users" | "map" | "clock" | "wallet" | "shield" | "landmark" | "calendar" | "book"   // G30-2: book
      | "building"                 // G33-1
      | "history"                  // G45-3b
      | "holiday";                 // G45-5b
  managersOnly?: boolean;          // owner / admin only (as the page itself checks)
}
export interface SettingsGroup { title: string; cards: SettingsCard[] }

export const SETTINGS_GROUPS: SettingsGroup[] = [
  {
    title: "Perusahaan & akses",
    cards: [
      { href: "/dashboard/profil-perusahaan", title: "Profil perusahaan", icon: "building", managersOnly: true,   // G33-1
        hint: "Logo, nama, alamat dan telepon perusahaan, seperti tampil di slip gaji." },
      { href: "/dashboard/pengguna", title: "Pengguna", icon: "users", managersOnly: true,
        hint: "Akun kantor (HR, finance, admin): tambah, ubah peran, reset password." },
      { href: "/dashboard/akses", title: "Akses pengguna", icon: "shield",                     // G39-1
        hint: "Apa yang boleh dibuka setiap peran staf: Tidak, Lihat atau Ubah per bagian." },
      { href: "/dashboard/riwayat", title: "Riwayat perubahan", icon: "history",                // G45-3b: not for Staf HR
        hint: "Siapa mengubah apa, kapan, dan sebagai apa: HR, Staf HR atau karyawan." },
      { href: "/dashboard/lokasi", title: "Lokasi absen", icon: "map",
        hint: "Tempat kerja, radius absen HP, mesin finger." },
      { href: "/dashboard/shift", title: "Shift & jam kerja", icon: "clock",
        hint: "Jam masuk dan pulang, toleransi, shift malam." },
    ],
  },
  {                                                                                            // G43-3b
    title: "Karyawan",
    cards: [
      { href: "/dashboard/pengingat-kontrak", title: "Pengingat kontrak", icon: "calendar",
        hint: "Ingatkan HR sebelum kontrak (PKWT) habis dan masa percobaan selesai; email mingguan." },
    ],
  },
  {
    title: "Aturan gaji",
    cards: [
      { href: "/dashboard/payroll/pengaturan", title: "Pengaturan payroll", icon: "wallet",
        hint: "Periode, lembur, uang makan, terlambat, kubikasi, kasbon dari HP, BPJS, PPh 21, slip." },
      { href: "/dashboard/payroll/aturan-uu", title: "Aturan perusahaan vs UU", icon: "shield",
        hint: "Bandingkan aturan perusahaan dengan undang-undang." },
      { href: "/dashboard/payroll/saldo-pph21", title: "Saldo awal PPh 21", icon: "landmark",
        hint: "Penghasilan dan PPh 21 sebelum memakai SeeGaji tahun ini." },
    ],
  },
  {
    title: "Cuti & hari libur",
    cards: [
      { href: "/dashboard/hari-libur", title: "Hari libur", icon: "holiday",                    // G45-5b
        hint: "Libur nasional dan cuti bersama: pilih Libur atau Masuk, sekali setahun." },
      { href: "/dashboard/cuti/pengaturan", title: "Pengaturan cuti", icon: "calendar",
        hint: "Jatah cuti, cuti bersama, aturan sakit dan izin." },
    ],
  },
  {                                                                                            // G30-2
    title: "Bantuan",
    cards: [
      { href: "/dashboard/panduan", title: "Panduan SeeGaji", icon: "book",
        hint: "Cara kerja bulanan HR, kasbon, dan kenapa angkanya begini, dengan aturan perusahaan Anda." },
    ],
  },
];

export const SETTINGS_HUB = "/dashboard/pengaturan";

/** Every page that belongs under "Pengaturan" (the hub and its cards). */
export function isSettingsPath(pathname: string): boolean {
  if (pathname === SETTINGS_HUB) return true;
  return SETTINGS_GROUPS.some((g) => g.cards.some((c) => pathname === c.href || pathname.startsWith(c.href + "/")));
}
