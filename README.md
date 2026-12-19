# SIARMADA — Armada & Perawatan Kendaraan

Aplikasi sistem informasi enterprise hari ke-12 dari program
**365 Aplikasi Enterprise** (satu aplikasi berbeda per hari, mulai 8 Desember 2026).
Domain: **logistik** — pengelolaan armada campuran, surat jalan, perawatan
berkala, dan biaya BBM untuk perusahaan operasional/logistik.

Dibangun dengan Python 3.12 standard library + SQLite + frontend vanilla,
tanpa dependensi eksternal.

## Fitur inti

- **Master armada**: kategori kendaraan, kendaraan (plat unik, odometer,
  masa berlaku STNK/KIR/asuransi), sopir (kelas SIM + kedaluwarsa).
- **Surat jalan**: buat → berangkat → selesai/batal, dengan validasi server:
  kendaraan di bengkel/rusak tidak bisa dijadwalkan, SIM kedaluwarsa ditolak,
  kelas SIM harus sesuai kategori (truk B1/B2, motor C), kendaraan dan sopir
  tidak boleh dobel jadwal pada tanggal yang sama.
- **Perawatan**: jadwal → proses (kendaraan masuk bengkel) → selesai dengan
  biaya dan target servis berikutnya otomatis (+5.000 km / +180 hari).
- **Catatan BBM**: liter, harga, total otomatis, odometer tidak boleh mundur,
  efisiensi km/L full-to-full per kendaraan.
- **Dashboard KPI**: kesiapan armada %, perjalanan & jarak 30 hari, biaya BBM,
  biaya perawatan, biaya per km, efisiensi rata-rata, peringatan dokumen
  (STNK/KIR/asuransi/SIM ≤30 hari) dan servis jatuh tempo.
- **RBAC** admin / operasional / mekanik / viewer, audit log, ekspor CSV
  perjalanan dan armada.

## Screenshot

Halaman login dengan akun demo per peran.

![Login SIARMADA](docs/screenshots/login.png)

Dashboard KPI armada dan peringatan dokumen/servis setelah login admin.

![Dashboard SIARMADA](docs/screenshots/dashboard.png)

Halaman fitur inti: riwayat surat jalan selesai dengan rute, odometer, jarak, dan biaya.

![Perjalanan SIARMADA](docs/screenshots/perjalanan.png)

## Menjalankan

```bash
python3 app.py          # http://127.0.0.1:8012 (PORT dan SIARMADA_DB bisa diatur via env)
```

Database SQLite dibuat dan diisi seed demo otomatis saat pertama jalan
(10 kendaraan, 6 sopir, 23 surat jalan, perawatan, catatan BBM — tanggal
relatif terhadap hari ini agar KPI selalu hidup).

Akun demo: `admin/admin123`, `operasional/operasional123`,
`mekanik/mekanik123`, `viewer/viewer123`. Ganti sebelum dipakai nyata.

Docker:

```bash
docker build -t siarmada . && docker run -p 8012:8012 siarmada
```

## Pengujian

```bash
python3 -m unittest discover -s tests -v   # 18 unittest aturan bisnis
```

Hasil uji dan vonis audit: lihat `docs/06-AUDIT.md`.
Dokumen pipeline: `docs/01-SRS.md` s.d. `docs/06-AUDIT.md`.

## Lisensi

MIT — lihat `LICENSE`.
