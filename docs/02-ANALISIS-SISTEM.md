# 02 — Analisis Sistem SIARMADA

## Proses saat ini vs usulan
| Aspek | Saat ini (manual) | Usulan (SIARMADA) |
|---|---|---|
| Surat jalan | Kertas, dobel jadwal ketahuan di lapangan | Cek bentrok kendaraan+sopir per tanggal di server |
| Kelayakan sopir | SIM dicek visual, sering terlewat | SIM kedaluwarsa & kelas SIM divalidasi saat buat surat jalan dan saat berangkat |
| Status kendaraan | Tanya-tanya / grup chat | Status SIAP/JALAN/SERVIS/RUSAK selalu mutakhir dari alur surat jalan & perawatan |
| Servis berkala | Ingatan mekanik | Target servis berikutnya dihitung otomatis (+5.000 km / +180 hari), peringatan di dashboard |
| Dokumen | STNK/KIR/SIM kedaluwarsa ketahuan saat razia | Peringatan ≤30 hari di dashboard |
| Biaya armada | Nota BBM menumpuk | Biaya BBM + perawatan per km terhitung 30 hari terakhir |

## Surface-area scan
- **Sumber data**: input operasional/mekanik; seed demo bertanggal relatif.
- **Komponen bersama**: autentikasi + RBAC, audit log, ekspor CSV (pola baku pipeline).
- **Kesegaran data**: status kendaraan berubah hanya lewat transisi surat jalan,
  perawatan, atau penandaan manual RUSAK/NONAKTIF/SIAP — tidak ada edit status bebas.
- **Privasi**: nomor SIM dan telepon sopir hanya tampil untuk pengguna login;
  tidak ada data pelanggan.
- **Edge state**: armada kosong (KPI persen null, bukan div-by-zero), kendaraan
  tanpa catatan BBM (efisiensi null), odometer mundur ditolak di semua jalur,
  perjalanan dibatalkan saat BERANGKAT mengembalikan kendaraan ke SIAP,
  perawatan tidak bisa dimulai saat kendaraan JALAN atau sudah SERVIS.

## Mesin status
- Kendaraan: SIAP ⇄ JALAN (surat jalan), SIAP ⇄ SERVIS (perawatan),
  SIAP ⇄ RUSAK/NONAKTIF (manual, tidak saat JALAN).
- Perjalanan: DIJADWALKAN → BERANGKAT → SELESAI; DIJADWALKAN/BERANGKAT → BATAL.
- Perawatan: TERJADWAL → PROSES → SELESAI; TERJADWAL → BATAL.
