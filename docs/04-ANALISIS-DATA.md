# 04 — Analisis Data & KPI SIARMADA

## Definisi KPI dashboard
| KPI | Definisi |
|---|---|
| Total armada | Kendaraan berstatus selain NONAKTIF |
| Kesiapan % | Kendaraan SIAP / total armada × 100 |
| Sedang jalan / di bengkel / rusak | Hitung kendaraan per status JALAN/SERVIS/RUSAK |
| Perjalanan 7/30 hari | Surat jalan SELESAI dengan return_date dalam jendela |
| Jarak 30 hari | Σ distance_km perjalanan SELESAI 30 hari |
| Biaya BBM 30 hari | Σ total_cost fuel_logs 30 hari |
| Biaya perawatan 30 hari | Σ cost perawatan SELESAI 30 hari |
| Biaya per km | (biaya BBM + biaya perawatan) / jarak 30 hari; null bila jarak 0 |
| Efisiensi km/L | Full-to-full per kendaraan: (odometer isi terakhir − pertama) / Σ liter setelah isi pertama; rata-rata antar kendaraan yang datanya cukup |
| Servis jatuh tempo | Perawatan SELESAI terakhir per kendaraan: next_service_date ≤14 hari lagi, atau odometer ≥ target −500 km |
| Peringatan dokumen | STNK/KIR/asuransi/SIM kedaluwarsa ≤30 hari atau sudah lewat |

## Insight dari data seed (19 Des 2026)
- Kesiapan 60% (6/10): 2 jalan, 1 bengkel (Hiace rem), 1 rusak (Brio) —
  kapasitas cadangan tipis untuk pesanan mendadak.
- 20 perjalanan/3.150 km dalam 30 hari; biaya per km Rp2.035 didominasi BBM
  (Rp5.444.000) dibanding perawatan (Rp965.000).
- Efisiensi: motor kurir 40,6 km/L, Avanza 12,0, Hilux/Traga 10,0, Canter
  6,7 km/L — truk tua paling boros, kandidat evaluasi peremajaan.
- Risiko kepatuhan nyata: SIM B1 satu sopir sudah lewat, KIR Carry lewat,
  STNK Canter dan SIM A Rudi habis Januari, servis Canter lewat target
  tanggal dan Hino jatuh tempo 29 Des.
