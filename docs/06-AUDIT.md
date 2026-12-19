# 06 — Audit SIARMADA

Tanggal audit: 19 Desember 2026 (hari ke-12).

## Bukti pengujian
- 18 unittest LULUS (1,1 dtk): plat unik ternormalisasi, kelas SIM per
  kategori, SIM kedaluwarsa, bentrok kendaraan/sopir, alur berangkat-selesai
  & odometer, odometer mundur ditolak, batal membebaskan kendaraan,
  kendaraan bengkel/rusak tidak bisa dijadwalkan, alur perawatan & target
  servis berikutnya, servis tidak bisa mulai saat jalan, servis jatuh tempo,
  total & penjaga odometer BBM, efisiensi full-to-full, RBAC lapisan bisnis,
  peringatan dokumen, KPI dashboard, hash password.
- Uji asap HTTP ke server nyata (port 8012): health 200, tanpa login 401,
  login salah 401, login admin 200, 7 endpoint GET 200 (10 kendaraan,
  6 sopir, 2 perjalanan BERANGKAT, 9 perawatan, 13 catatan BBM, 5 kategori),
  CSV perjalanan 24 baris & armada 11 baris, viewer buat surat jalan 403,
  mekanik buat surat jalan 403, operasional mulai servis 403,
  SIM kedaluwarsa 400, SIM A bawa truk 400, buat surat jalan valid 201.
- Screenshot Playwright Chromium 1440×900 (login, dashboard, perjalanan)
  diperiksa visual: UI terisi data seed, KPI & peringatan tampil benar.

## Keamanan
- Password PBKDF2-HMAC-SHA256 200.000 iterasi + salt acak; sesi token acak
  cookie HttpOnly SameSite=Lax; RBAC ditegakkan di handler dan lapisan bisnis.
- Semua SQL terparameterisasi, tanpa SELECT *, list LIMIT/OFFSET, output HTML
  di-escape di frontend.
- Audit log untuk buat/berangkat/selesai/batal, perawatan, BBM, status kendaraan.

## Sisa risiko (jujur)
- Password demo harus diganti sebelum dipakai nyata; belum ada ganti password UI.
- HTTP lokal tanpa TLS — jangan expose ke internet tanpa reverse proxy TLS.
- Belum ada CSRF token (SameSite=Lax mengurangi, bukan menghilangkan) dan
  rate limit login.
- Sesi in-memory: restart server = semua logout; satu proses saja.
- Interval servis (5.000 km/180 hari), peta kelas SIM, dan ambang peringatan
  adalah konstanta kode, belum bisa diatur per kendaraan/kategori.
- Efisiensi BBM full-to-full mengasumsikan isi penuh; isi parsial membuat
  angka per kendaraan kurang presisi.
- Belum ada GPS/telematika, foto kerusakan, atau notifikasi otomatis.

## Vonis
**LULUS DENGAN CATATAN** — berfungsi penuh dan teruji untuk pemakaian
internal/demo; catatan di atas wajib dibereskan sebelum produksi terbuka.
