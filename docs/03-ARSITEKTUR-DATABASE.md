# 03 — Arsitektur Database SIARMADA

Mengikuti skill `database-architecture`: pola query dulu, skema 3NF, index hanya
pada kolom WHERE/JOIN/ORDER BY nyata, parameterized query, tanpa SELECT *,
list selalu LIMIT/OFFSET.

## Pola query utama
1. Dashboard: agregat status kendaraan, perjalanan SELESAI 7/30 hari, biaya BBM
   & perawatan 30 hari → index `trips(status,depart_date)`, `fuel_logs(fill_date)`,
   `maintenance(completed_date)`.
2. Daftar perjalanan per status urut tanggal → `trips(status,depart_date)`.
3. Cek bentrok dispatch: kendaraan/sopir + tanggal + status aktif →
   `trips(vehicle_id,status)`, `trips(driver_id,status)`.
4. Perawatan per kendaraan & antrean terjadwal →
   `maintenance(vehicle_id,status)`, `maintenance(status,scheduled_date)`.
5. Efisiensi BBM per kendaraan urut tanggal → `fuel_logs(vehicle_id,fill_date)`.
6. Peringatan SIM → `drivers(is_active,license_expiry)`.

## Skema (3NF)
`vehicle_categories` ← `vehicles` (plat UNIQUE); `drivers`; `users`
(role CHECK, driver_id opsional); `trips` (FK kendaraan+sopir, kode UNIQUE,
CHECK biaya ≥0, status CHECK); `maintenance` (FK kendaraan, kode UNIQUE);
`fuel_logs` (FK kendaraan+sopir, CHECK liter/harga >0); `audit_log`.
Fakta turunan (jarak, total BBM, target servis berikutnya) disimpan saat
transisi karena menjadi catatan historis resmi surat jalan/servis.
Foreign key aktif (`PRAGMA foreign_keys=ON`) di setiap koneksi.

## Keputusan
- SQLite (embedded, satu file) sesuai stack baku; PostgreSQL bila multi-cabang.
- Tanggal ISO `YYYY-MM-DD` teks agar perbandingan leksikografis = kronologis.
- Odometer kendaraan adalah nilai maksimum yang pernah tercatat (MAX), tidak
  pernah mundur — dijaga di lapisan bisnis dan diuji unit.
