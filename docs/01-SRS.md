# 01 — SRS SIARMADA (Armada & Perawatan Kendaraan)

Hari ke-12 program 365 Aplikasi Enterprise (19 Desember 2026). Domain: logistik.

## Masalah bisnis
Perusahaan logistik/operasional dengan armada campuran (truk, pickup, minibus,
mobil penumpang, motor kurir) sering mengelola surat jalan, servis, dan BBM
lewat kertas/Excel terpisah. Akibatnya: kendaraan dijadwalkan dobel, sopir
berangkat dengan SIM kedaluwarsa atau kelas SIM tidak sesuai, servis berkala
terlewat, STNK/KIR kedaluwarsa tanpa peringatan, dan biaya per km tidak
pernah terhitung.

## Aktor
- **Admin** — semua akses, termasuk audit log.
- **Operasional** — master kendaraan/sopir, surat jalan, catatan BBM.
- **Mekanik** — jadwal dan pengerjaan perawatan, tandai kendaraan rusak/siap.
- **Viewer (manajemen)** — hanya membaca dashboard dan laporan.

## Kebutuhan fungsional
1. Master kategori kendaraan, kendaraan (plat unik, odometer, STNK/KIR/asuransi),
   dan sopir (kelas SIM + kedaluwarsa).
2. Surat jalan: buat (DIJADWALKAN) → berangkat (BERANGKAT, kendaraan JALAN) →
   selesai (SELESAI, jarak & biaya tercatat, kendaraan SIAP) / batal.
3. Aturan dispatch di server: kendaraan SERVIS/RUSAK/NONAKTIF tidak bisa
   dijadwalkan; SIM kedaluwarsa ditolak; kelas SIM harus sesuai kategori
   (TRUK B1/B2, MOTOR C, lainnya A/B1/B2); kendaraan dan sopir tidak boleh
   punya dua surat jalan aktif pada tanggal yang sama.
4. Perawatan: jadwal (TERJADWAL) → proses (kendaraan SERVIS) → selesai
   (biaya, odometer, target servis berikutnya = +5.000 km / +180 hari) / batal.
5. Catatan BBM per kendaraan: liter, harga, total otomatis, odometer tidak
   boleh mundur; efisiensi km/L full-to-full.
6. Dashboard KPI + peringatan dokumen (STNK/KIR/asuransi/SIM ≤30 hari) dan
   servis jatuh tempo (tanggal ≤14 hari atau odometer mendekati target).
7. Ekspor CSV perjalanan dan armada; audit log setiap aksi penting.

## Kebutuhan non-fungsional
- Python 3.12 standard library + SQLite, satu perintah jalan, tanpa instalasi.
- Password PBKDF2-HMAC-SHA256 200.000 iterasi, sesi cookie HttpOnly SameSite=Lax.
- Query terparameterisasi, tanpa SELECT *, list berpaginasi (LIMIT/OFFSET).
